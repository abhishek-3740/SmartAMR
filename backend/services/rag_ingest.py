"""Knowledge-base ingestion and dataset validation for the RAG pipeline.

All functions raise explicit errors rather than fabricating documents or
silently dropping invalid rows.
"""

from __future__ import annotations

import html
import json
import logging
import math
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from core.species import UnsupportedSpeciesError, normalize_species, species_display_name

logger = logging.getLogger(__name__)

ANTIBIOTIC_COLS = [
    "AMX/AMP",
    "AMC",
    "CZ",
    "FOX",
    "CTX/CRO",
    "IPM",
    "GEN",
    "AN",
    "Acide nalidixique",
    "ofx",
    "CIP",
    "C",
    "Co-trimoxazole",
    "Furanes",
    "colistine",
]

SPECIES_COLUMN_ALIASES = ("souches", "species", "bacterium", "organism")
MISSING_TOKENS = {"", "na", "n/a", "nan", "none", "null", "?"}


class DocumentIngestionError(ValueError):
    """Raised when a source document cannot be converted to usable text."""


class DatasetValidationError(ValueError):
    """Raised when an AMR dataset fails schema/quality validation."""


class ProvenanceError(ValueError):
    """Raised when required source provenance metadata is missing."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() in {"script", "style", "nav", "header", "footer", "noscript"}:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "nav", "header", "footer", "noscript"}:
            if self._skip_depth:
                self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def text(self) -> str:
        return " ".join("".join(self._parts).split())


def extract_html_text(raw_html: str) -> str:
    """Extract readable text from HTML, preferring BeautifulSoup if installed."""
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(raw_html, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
            tag.decompose()
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        body = " ".join(soup.get_text(" ").split())
        return f"{title}\n\n{body}".strip() if title and not body.startswith(title) else body
    except ImportError:
        parser = _HTMLTextExtractor()
        parser.feed(raw_html)
        return parser.text()


def load_provenance(
    file_path: Path,
    raw_docs_dir: Path | None = None,
    *,
    required: bool = False,
) -> dict[str, Any]:
    """Load provenance from a ``<file>.meta.json`` sidecar or a manifest.json."""
    meta: dict[str, Any] = {}
    sidecar = file_path.with_name(file_path.name + ".meta.json")
    if sidecar.is_file():
        try:
            meta = json.loads(sidecar.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ProvenanceError(
                f"Could not parse provenance sidecar '{sidecar}': {exc}"
            ) from exc
    elif raw_docs_dir is not None:
        manifest_path = raw_docs_dir / "manifest.json"
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise ProvenanceError(
                    f"Could not parse manifest '{manifest_path}': {exc}"
                ) from exc
            if isinstance(manifest, dict):
                rel = None
                try:
                    rel = file_path.resolve().relative_to(raw_docs_dir.resolve()).as_posix()
                except ValueError:
                    rel = file_path.name
                meta = manifest.get(rel) or manifest.get(file_path.name) or {}

    if required and not meta:
        raise ProvenanceError(
            f"Provenance metadata is required for '{file_path}'. "
            f"Create '{sidecar.name}' with at least title and source fields."
        )

    title = _clean_text(meta.get("title")) or file_path.stem.replace("_", " ")
    source = _clean_text(meta.get("source"))
    if required and not source:
        raise ProvenanceError(
            f"Provenance metadata for '{file_path}' must include a non-empty 'source'."
        )
    return {
        **meta,
        "title": title,
        "source": source or "local_file",
        "url": meta.get("url"),
        "publication": meta.get("publication"),
        "version": meta.get("version"),
        "ingested_at": _clean_text(meta.get("ingested_at")) or utc_now_iso(),
        "license_note": meta.get("license_note"),
    }


def _metadata_from_provenance(
    provenance: dict[str, Any],
    provenance_id: str,
    source_type: str,
    category: str,
) -> dict[str, Any]:
    return {
        "provenance_id": provenance_id,
        "title": provenance.get("title"),
        "source": provenance.get("source"),
        "source_type": source_type,
        "url": provenance.get("url"),
        "publication": provenance.get("publication"),
        "version": provenance.get("version"),
        "ingested_at": provenance.get("ingested_at"),
        "license_note": provenance.get("license_note"),
        "category": category,
    }


def parse_susceptibility_value(value: Any) -> int | None:
    """Return 1=Resistant, 0=Susceptible, None=missing. Invalid -> ValueError."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return None
        if value == 1:
            return 1
        if value == 0:
            return 0
        raise ValueError(f"invalid susceptibility label {value!r}")
    text = str(value).strip().casefold()
    if text in MISSING_TOKENS:
        return None
    if text in {"1", "1.0", "r", "resistant"}:
        return 1
    if text in {"0", "0.0", "s", "susceptible"}:
        return 0
    raise ValueError(f"invalid susceptibility label {value!r}")


def _parse_onehot_value(value: Any) -> int:
    if value is None:
        return 0
    try:
        if pd.isna(value):
            return 0
    except (TypeError, ValueError):
        pass
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        if value == 1:
            return 1
        if value == 0:
            return 0
        raise ValueError(f"invalid one-hot value {value!r}")
    text = str(value).strip().casefold()
    if text in {"", "na", "n/a", "nan", "none", "null"}:
        return 0
    if text in {"1", "1.0", "true"}:
        return 1
    if text in {"0", "0.0", "false"}:
        return 0
    raise ValueError(f"invalid one-hot value {value!r}")


def validate_amr_dataset(
    dataset_path: str | Path,
    provenance: dict[str, Any],
    *,
    raw_docs_dir: Path | None = None,
) -> tuple[list[Document], dict[str, Any]]:
    """Validate an AMR dataset and produce per-species/antibiotic stat docs.

    Supports both:
      - wide format with an explicit species column (``Souches``/``species``)
      - wide one-hot format with ``Souches_<species>`` columns

    Susceptibility values accept 0/1 or S/R/Susceptible/Resistant. Missing
    susceptibility values are excluded from counts, never counted as
    susceptible. Duplicate rows, missing species, invalid species, invalid
    labels and missing antibiotic columns raise DatasetValidationError.
    """
    path = Path(dataset_path)
    if not path.is_file():
        raise DatasetValidationError(f"Dataset file not found: '{path}'")

    if not _clean_text(provenance.get("title")) or not _clean_text(provenance.get("source")):
        raise ProvenanceError(
            f"Dataset '{path}' requires provenance with non-empty title and source."
        )

    sep = "\t" if path.suffix.lower() in {".tsv", ".tab"} else ","
    try:
        df = pd.read_csv(path, sep=sep, dtype=object, keep_default_na=True)
    except Exception as exc:
        raise DatasetValidationError(
            f"Could not read dataset '{path}': {exc}"
        ) from exc

    df.columns = [str(c).lstrip("\ufeff").strip() for c in df.columns]
    if len(set(df.columns)) != len(df.columns):
        raise DatasetValidationError("Dataset contains duplicate column names.")
    if df.empty:
        raise DatasetValidationError("Dataset contains no data rows.")

    # Check duplicate records before any normalization hides them.
    duplicate_mask = df.duplicated(keep=False)
    if duplicate_mask.any():
        duplicate_rows = int(duplicate_mask.sum())
        raise DatasetValidationError(
            f"Dataset contains {duplicate_rows} duplicate record(s); "
            "remove or resolve duplicates before ingestion."
        )

    # Resolve required antibiotic columns (case-insensitive fallback).
    casefold_cols: dict[str, str] = {}
    for col in df.columns:
        casefold_cols.setdefault(col.casefold(), col)
    antibiotic_col_map: dict[str, str] = {}
    missing_abs: list[str] = []
    for expected in ANTIBIOTIC_COLS:
        if expected in df.columns:
            antibiotic_col_map[expected] = expected
        elif expected.casefold() in casefold_cols:
            antibiotic_col_map[expected] = casefold_cols[expected.casefold()]
        else:
            missing_abs.append(expected)
    if missing_abs:
        raise DatasetValidationError(
            "Dataset is missing required antibiotic columns: "
            + ", ".join(missing_abs)
        )

    # Resolve species representation.
    explicit_species_col = None
    for alias in SPECIES_COLUMN_ALIASES:
        if alias in casefold_cols:
            explicit_species_col = casefold_cols[alias]
            break
    souches_cols = [c for c in df.columns if c.casefold().startswith("souches_")]
    onehot_map: dict[str, str] = {}
    if explicit_species_col and souches_cols:
        raise DatasetValidationError(
            "Dataset contains both an explicit species column and Souches_* "
            "one-hot columns; supply one representation."
        )
    if not explicit_species_col and not souches_cols:
        raise DatasetValidationError(
            "Dataset must include a species column (Souches/species/organism) "
            "or Souches_<species> one-hot columns."
        )
    if souches_cols:
        for col in souches_cols:
            raw_species = col[len("souches_"):]
            try:
                canonical = normalize_species(raw_species)
            except UnsupportedSpeciesError as exc:
                raise DatasetValidationError(
                    f"Unsupported species in column '{col}': {exc}"
                ) from exc
            if canonical in onehot_map.values():
                raise DatasetValidationError(
                    f"Duplicate species columns for '{canonical}' in dataset."
                )
            onehot_map[col] = canonical

    species_values: list[str] = []
    counts: dict[str, dict[str, dict[str, int]]] = {}
    rows_with_missing_labels = 0
    missing_by_antibiotic = {ab: 0 for ab in ANTIBIOTIC_COLS}

    for idx, row in df.iterrows():
        csv_line = idx + 2 if isinstance(idx, int) else str(idx)
        if explicit_species_col:
            raw_species = row[explicit_species_col]
            if raw_species is None or _clean_text(raw_species) == "":
                raise DatasetValidationError(
                    f"Row {csv_line}: missing species value in '{explicit_species_col}'."
                )
            try:
                canonical_species = normalize_species(_clean_text(raw_species))
            except UnsupportedSpeciesError as exc:
                raise DatasetValidationError(
                    f"Row {csv_line}: {exc}"
                ) from exc
        else:
            active: list[str] = []
            for col, canonical in onehot_map.items():
                try:
                    active_val = _parse_onehot_value(row[col])
                except ValueError as exc:
                    raise DatasetValidationError(
                        f"Row {csv_line}: column '{col}': {exc}"
                    ) from exc
                if active_val == 1:
                    active.append(canonical)
            if len(active) != 1:
                raise DatasetValidationError(
                    f"Row {csv_line}: species one-hot columns must contain "
                    f"exactly one active species (found {len(active)})."
                )
            canonical_species = active[0]

        species_values.append(canonical_species)
        species_counts = counts.setdefault(
            canonical_species,
            {ab: {"susceptible": 0, "resistant": 0, "missing": 0} for ab in ANTIBIOTIC_COLS},
        )

        row_had_missing = False
        for ab in ANTIBIOTIC_COLS:
            col = antibiotic_col_map[ab]
            try:
                parsed = parse_susceptibility_value(row[col])
            except ValueError as exc:
                raise DatasetValidationError(
                    f"Row {csv_line}: antibiotic column '{col}': {exc}"
                ) from exc
            if parsed is None:
                species_counts[ab]["missing"] += 1
                missing_by_antibiotic[ab] += 1
                row_had_missing = True
            elif parsed == 1:
                species_counts[ab]["resistant"] += 1
            else:
                species_counts[ab]["susceptible"] += 1
        if row_had_missing:
            rows_with_missing_labels += 1

    for ab in ANTIBIOTIC_COLS:
        total_valid = sum(
            counts[sp][ab]["susceptible"] + counts[sp][ab]["resistant"]
            for sp in counts
        )
        if total_valid == 0:
            raise DatasetValidationError(
                f"Antibiotic column '{ab}' has no valid susceptibility values "
                "(all missing); refusing to ingest."
            )

    provenance_id = f"dataset:{path.name}:{provenance.get('source')}"
    base_meta = _metadata_from_provenance(
        provenance, provenance_id, "local_dataset", "statistics"
    )
    base_meta.update(
        {
            "license_note": provenance.get("license_note"),
            "dataset_rows_total": int(len(df)),
            "rows_with_missing_labels": rows_with_missing_labels,
        }
    )

    docs: list[Document] = []
    for canonical_species, ab_counts in sorted(counts.items()):
        display = species_display_name(canonical_species)
        for ab in ANTIBIOTIC_COLS:
            c = ab_counts[ab]
            valid = c["susceptible"] + c["resistant"]
            if valid == 0:
                continue
            sus_pct = round(c["susceptible"] / valid * 100, 1)
            res_pct = round(c["resistant"] / valid * 100, 1)
            text = (
                f"Local AMR dataset statistics — {display} vs {ab}: "
                f"{valid} valid records ({c['susceptible']} susceptible [{sus_pct}%], "
                f"{c['resistant']} resistant [{res_pct}%], "
                f"{c['missing']} missing/excluded). "
                f"Dataset source: {provenance.get('title')} ({provenance.get('source')}). "
                "This is historical dataset statistics, not a treatment guideline."
            )
            meta = {
                **base_meta,
                "organism": canonical_species,
                "antibiotic": ab,
                "valid_records": valid,
                "susceptible": c["susceptible"],
                "resistant": c["resistant"],
                "missing": c["missing"],
                "chunk_index": len(docs),
            }
            docs.append(Document(page_content=text, metadata=meta))

    if not docs:
        raise DatasetValidationError("Dataset produced no statistics documents.")

    summary = {
        "path": str(path),
        "source": provenance.get("source"),
        "title": provenance.get("title"),
        "url": provenance.get("url"),
        "version": provenance.get("version"),
        "ingested_at": provenance.get("ingested_at"),
        "rows_total": int(len(df)),
        "rows_with_missing_labels": rows_with_missing_labels,
        "species": sorted(counts.keys()),
        "missing_values_by_antibiotic": missing_by_antibiotic,
        "stat_documents": len(docs),
    }
    return docs, summary


def load_card_tsv(
    path: str | Path,
    provenance: dict[str, Any],
    provenance_id: str,
) -> list[Document]:
    """Ingest CARD's aro_index.tsv into mechanism documents."""
    tsv_path = Path(path)
    try:
        df = pd.read_csv(tsv_path, sep="\t", dtype=str).fillna("")
    except Exception as exc:
        raise DocumentIngestionError(
            f"Could not read CARD TSV '{tsv_path}': {exc}"
        ) from exc

    required = ["ARO Name", "AMR Gene Family", "Drug Class", "Resistance Mechanism"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise DocumentIngestionError(
            f"CARD TSV '{tsv_path}' is missing required columns: {', '.join(missing)}"
        )

    base_meta = _metadata_from_provenance(
        provenance, provenance_id, "card", "mechanism"
    )
    docs: list[Document] = []
    for idx, row in df.iterrows():
        name = _clean_text(row.get("ARO Name"))
        family = _clean_text(row.get("AMR Gene Family"))
        drug_class = _clean_text(row.get("Drug Class"))
        mechanism = _clean_text(row.get("Resistance Mechanism"))
        accession = _clean_text(row.get("ARO Accession"))
        model_name = _clean_text(row.get("Model Name"))
        if not (name or family or drug_class or mechanism):
            continue
        text = (
            f"CARD antimicrobial resistance entry: {name or 'unnamed entry'}. "
            f"AMR gene family: {family or 'not specified'}. "
            f"Drug class affected: {drug_class or 'not specified'}. "
            f"Resistance mechanism: {mechanism or 'not specified'}. "
            f"ARO accession: {accession or 'not specified'}. "
            f"Model name: {model_name or 'not specified'}."
        )
        docs.append(
            Document(
                page_content=text,
                metadata={
                    **base_meta,
                    "entry_name": name,
                    "aro_accession": accession,
                    "gene_family": family,
                    "drug_class": drug_class,
                    "resistance_mechanism": mechanism,
                    "chunk_index": idx if isinstance(idx, int) else len(docs),
                },
            )
        )

    if not docs:
        raise DocumentIngestionError(f"CARD TSV '{tsv_path}' contained no entries.")
    return docs


def load_text_file(
    path: str | Path,
    provenance: dict[str, Any],
    provenance_id: str,
) -> list[Document]:
    file_path = Path(path)
    try:
        raw = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raw = file_path.read_text(encoding="latin-1")

    suffix = file_path.suffix.lower()
    if suffix in {".html", ".htm"}:
        text = extract_html_text(raw)
    else:
        text = raw.strip()

    if not text:
        raise DocumentIngestionError(f"Document '{file_path}' contains no extractable text.")

    base_meta = _metadata_from_provenance(
        provenance,
        provenance_id,
        "html" if suffix in {".html", ".htm"} else "text",
        provenance.get("category") or "guideline",
    )
    return [Document(page_content=text, metadata=base_meta)]


def load_pdf_file(
    path: str | Path,
    provenance: dict[str, Any],
    provenance_id: str,
) -> list[Document]:
    file_path = Path(path)
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise DocumentIngestionError(
            "PDF ingestion requires pypdf (install backend requirements)."
        ) from exc

    try:
        reader = PdfReader(str(file_path))
    except Exception as exc:
        raise DocumentIngestionError(
            f"Could not read PDF '{file_path}': {exc}"
        ) from exc

    base_meta = _metadata_from_provenance(
        provenance, provenance_id, "pdf", provenance.get("category") or "guideline"
    )
    docs: list[Document] = []
    for page_num, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception as exc:
            raise DocumentIngestionError(
                f"Could not extract text from '{file_path}' page {page_num}: {exc}"
            ) from exc
        if text:
            docs.append(
                Document(
                    page_content=text,
                    metadata={**base_meta, "page": page_num},
                )
            )

    if not docs:
        raise DocumentIngestionError(f"PDF '{file_path}' contains no extractable text.")
    return docs


def split_documents(
    docs: Iterable[Document],
    *,
    chunk_size: int = 800,
    chunk_overlap: int = 100,
) -> list[Document]:
    """Chunk long documents while preserving provenance metadata."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=chunk_overlap
    )
    chunks: list[Document] = []
    for doc in docs:
        if len(doc.page_content) <= chunk_size:
            pieces = [doc]
        else:
            pieces = splitter.split_documents([doc])
        for piece_index, piece in enumerate(pieces):
            content = piece.page_content.strip()
            if not content:
                continue
            meta = dict(piece.metadata)
            meta["chunk_index"] = piece_index
            meta["chunk_total"] = len([p for p in pieces if p.page_content.strip()])
            chunks.append(Document(page_content=content, metadata=meta))
    return chunks


def ingest_raw_docs_dir(
    raw_docs_dir: str | Path,
    *,
    chunk_size: int = 800,
    chunk_overlap: int = 100,
) -> tuple[list[Document], list[dict[str, Any]]]:
    """Ingest supported files (PDF/HTML/TXT/MD/CARD TSV) from raw_docs."""
    directory = Path(raw_docs_dir)
    if not directory.is_dir():
        return [], []

    docs: list[Document] = []
    manifests: list[dict[str, Any]] = []
    files = sorted(
        p for p in directory.rglob("*") if p.is_file()
    )
    for path in files:
        if path.name.endswith(".meta.json") or path.name == "manifest.json":
            continue
        suffix = path.suffix.lower()
        rel = path.relative_to(directory).as_posix()

        # Skip ignored/unsupported files BEFORE requiring provenance: archives
        # and metadata JSON files are not source documents.
        if suffix in {".tar", ".bz2", ".gz", ".json"}:
            logger.info("[INGEST] Skipping non-document file '%s'", rel)
            continue
        if suffix not in {".pdf", ".html", ".htm", ".txt", ".md", ".markdown", ".tsv"}:
            logger.warning("[INGEST] Ignoring unsupported file '%s'", rel)
            continue

        provenance = load_provenance(path, directory, required=True)
        provenance_id = f"file:{rel}"

        if suffix == ".pdf":
            loaded = load_pdf_file(path, provenance, provenance_id)
            chunks = split_documents(
                loaded, chunk_size=chunk_size, chunk_overlap=chunk_overlap
            )
        elif suffix in {".html", ".htm", ".txt", ".md", ".markdown"}:
            loaded = load_text_file(path, provenance, provenance_id)
            chunks = split_documents(
                loaded, chunk_size=chunk_size, chunk_overlap=chunk_overlap
            )
        elif suffix == ".tsv":
            if path.name.lower() == "aro_index.tsv":
                loaded = load_card_tsv(path, provenance, provenance_id)
                chunks = loaded
            else:
                # Generic TSV is only treated as CARD if it has CARD columns.
                try:
                    columns = list(pd.read_csv(path, sep="\t", nrows=0).columns)
                except Exception as exc:
                    raise DocumentIngestionError(
                        f"Could not read TSV '{path}': {exc}"
                    ) from exc
                if "ARO Name" in columns and "Resistance Mechanism" in columns:
                    loaded = load_card_tsv(path, provenance, provenance_id)
                    chunks = loaded
                else:
                    raise DocumentIngestionError(
                        f"Unsupported TSV '{path}'. Supported TSV format is CARD "
                        "aro_index.tsv (use --dataset for AMR datasets)."
                    )

        if not chunks:
            raise DocumentIngestionError(f"File '{path}' produced no document chunks.")
        docs.extend(chunks)
        manifests.append(
            {
                "provenance_id": provenance_id,
                "file": rel,
                "file_type": suffix.lstrip("."),
                "chunks": len(chunks),
                "provenance": {
                    "title": provenance.get("title"),
                    "source": provenance.get("source"),
                    "url": provenance.get("url"),
                    "publication": provenance.get("publication"),
                    "version": provenance.get("version"),
                    "ingested_at": provenance.get("ingested_at"),
                    "license_note": provenance.get("license_note"),
                },
            }
        )
    return docs, manifests


def summarize_sources(docs: Iterable[Document]) -> list[dict[str, Any]]:
    """Group chunk metadata into per-source provenance summaries."""
    grouped: dict[str, dict[str, Any]] = {}
    categories: dict[str, set[str]] = {}
    for doc in docs:
        meta = doc.metadata
        key = meta.get("provenance_id") or f"{meta.get('source')}:{meta.get('title')}"
        if key not in grouped:
            grouped[key] = {
                "provenance_id": key,
                "title": meta.get("title"),
                "source": meta.get("source"),
                "source_type": meta.get("source_type"),
                "url": meta.get("url"),
                "publication": meta.get("publication"),
                "version": meta.get("version"),
                "ingested_at": meta.get("ingested_at"),
                "license_note": meta.get("license_note"),
                "chunk_count": 0,
            }
            categories[key] = set()
        grouped[key]["chunk_count"] += 1
        if meta.get("category"):
            categories[key].add(str(meta.get("category")))
    result = []
    for key, item in grouped.items():
        item["categories"] = sorted(categories[key])
        result.append(item)
    return sorted(result, key=lambda item: (item.get("source") or "", item.get("title") or ""))
