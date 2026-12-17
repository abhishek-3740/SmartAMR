"""RAG ingestion, provenance, index validation and retrieval tests.

Retrieval unit tests use deterministic fake embeddings against a temporary
isolated index; the committed production index is only metadata-validated here
(never rebuilt or populated with synthetic documents).
"""

from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.output_parsers import PydanticOutputParser

from core.config import settings
from services import langchain_rag as rag
from services import rag_ingest
from services.rag_ingest import (
    DatasetValidationError,
    DocumentIngestionError,
    ProvenanceError,
    extract_html_text,
    ingest_raw_docs_dir,
    load_card_tsv,
    load_provenance,
    load_text_file,
    parse_susceptibility_value,
    split_documents,
    summarize_sources,
    validate_amr_dataset,
)
from services.rag_index import (
    RAGIndexUnavailableError,
    index_status,
    validate_index,
    write_index_metadata,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
AB = rag_ingest.ANTIBIOTIC_COLS
VALID_PROVENANCE = {
    "title": "Test AMR Dataset",
    "source": "Test Clinical Lab",
    "url": "https://example.org/dataset",
    "version": "v1",
}


@pytest.fixture(autouse=True)
def clean_hf_env(monkeypatch):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGINGFACEHUB_API_TOKEN", raising=False)


def _write_csv(path: Path, header, rows, sep: str = ",") -> Path:
    lines = [sep.join(str(c) for c in header)]
    for row in rows:
        lines.append(sep.join("" if v is None else str(v) for v in row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _row(species, values: dict | None = None):
    values = values or {}
    return [species] + [values.get(ab, 0) for ab in AB]


def _sidecar(path: Path, metadata: dict) -> Path:
    sidecar = path.with_name(path.name + ".meta.json")
    sidecar.write_text(__import__("json").dumps(metadata), encoding="utf-8")
    return sidecar


# ── Provenance ────────────────────────────────────────────────────────────────


class TestProvenance:
    def test_sidecar_required_and_source_required(self, tmp_path):
        doc = tmp_path / "guide.txt"
        doc.write_text("Antimicrobial guidance", encoding="utf-8")

        with pytest.raises(ProvenanceError, match="required"):
            load_provenance(doc, tmp_path, required=True)

        _sidecar(doc, {"title": "Guide title"})
        with pytest.raises(ProvenanceError, match="non-empty 'source'"):
            load_provenance(doc, tmp_path, required=True)

    def test_valid_sidecar_is_loaded(self, tmp_path):
        doc = tmp_path / "guide.txt"
        doc.write_text("Antimicrobial guidance", encoding="utf-8")
        _sidecar(
            doc,
            {
                "title": "WHO AMR Fact Sheet",
                "source": "World Health Organization (WHO)",
                "url": "https://who.int/amr",
                "version": "retrieved 2026-01-01",
                "ingested_at": "2026-01-01T00:00:00+00:00",
                "category": "guideline",
            },
        )
        provenance = load_provenance(doc, tmp_path, required=True)
        assert provenance["title"] == "WHO AMR Fact Sheet"
        assert provenance["source"] == "World Health Organization (WHO)"
        assert provenance["url"] == "https://who.int/amr"
        assert provenance["version"] == "retrieved 2026-01-01"
        assert provenance["ingested_at"] == "2026-01-01T00:00:00+00:00"
        assert provenance["category"] == "guideline"

    def test_malformed_sidecar_raises(self, tmp_path):
        doc = tmp_path / "guide.txt"
        doc.write_text("x", encoding="utf-8")
        (tmp_path / "guide.txt.meta.json").write_text("{not json", encoding="utf-8")
        with pytest.raises(ProvenanceError, match="Could not parse provenance sidecar"):
            load_provenance(doc, tmp_path, required=True)

    def test_manifest_fallback(self, tmp_path):
        guide = tmp_path / "guides" / "who.html"
        guide.parent.mkdir(parents=True)
        guide.write_text("<p>content</p>", encoding="utf-8")
        (tmp_path / "manifest.json").write_text(
            '{"guides/who.html": {"title": "WHO Guide", "source": "WHO"}}',
            encoding="utf-8",
        )
        provenance = load_provenance(guide, tmp_path, required=True)
        assert provenance["title"] == "WHO Guide"
        assert provenance["source"] == "WHO"


# ── Document ingestion ────────────────────────────────────────────────────────


class TestDocumentIngestion:
    def test_extract_html_text_removes_scripts_styles_and_chrome(self):
        raw_html = """
        <html><head><title>AMR Page</title>
        <style>body { color: red; }</style>
        <script>alert('xss')</script></head>
        <body><nav>Skip navigation</nav><header>Site header</header>
        <main><p>Hello <b>AMR</b> world.</p></main>
        <footer>Footer text</footer><noscript>Enable JS</noscript></body></html>
        """
        text = extract_html_text(raw_html)
        assert "Hello AMR world." in text
        assert "alert" not in text
        assert "color: red" not in text
        assert "Skip navigation" not in text
        assert "Site header" not in text
        assert "Footer text" not in text
        assert "Enable JS" not in text

    def test_load_text_file_empty_raises(self, tmp_path):
        empty_html = tmp_path / "empty.html"
        empty_html.write_text(
            "<html><body><script>only code</script></body></html>", encoding="utf-8"
        )
        with pytest.raises(DocumentIngestionError, match="no extractable text"):
            load_text_file(empty_html, VALID_PROVENANCE, "file:empty.html")

    def test_split_documents_preserves_metadata_and_chunk_indexes(self):
        long_doc = Document(
            page_content="antimicrobial resistance guidance " * 30,
            metadata={"provenance_id": "file:long.txt", "title": "Long doc"},
        )
        chunks = split_documents([long_doc], chunk_size=100, chunk_overlap=20)
        assert len(chunks) > 1
        for i, chunk in enumerate(chunks):
            assert chunk.metadata["provenance_id"] == "file:long.txt"
            assert chunk.metadata["chunk_index"] == i
            assert chunk.metadata["chunk_total"] == len(chunks)
            assert chunk.page_content.strip()

        short_doc = Document(page_content="short", metadata={"provenance_id": "x"})
        short_chunks = split_documents([short_doc], chunk_size=100, chunk_overlap=20)
        assert len(short_chunks) == 1
        assert short_chunks[0].metadata["chunk_index"] == 0
        assert short_chunks[0].metadata["chunk_total"] == 1


class TestCardIngestion:
    HEADER = [
        "ARO Accession",
        "ARO Name",
        "AMR Gene Family",
        "Drug Class",
        "Resistance Mechanism",
        "Model Name",
    ]
    ROWS = [
        [
            "ARO:3000001",
            "TEM-1",
            "TEM beta-lactamase",
            "penam",
            "antibiotic inactivation",
            "TEM-1",
        ],
        [
            "ARO:3000020",
            "NDM-1",
            "NDM beta-lactamase",
            "carbapenem",
            "antibiotic inactivation",
            "NDM-1",
        ],
    ]

    def _write_card(self, path: Path):
        return _write_csv(path, self.HEADER, self.ROWS, sep="\t")

    def test_load_card_tsv_builds_provenanced_documents(self, tmp_path):
        path = self._write_card(tmp_path / "aro_index.tsv")
        provenance = {
            "title": "CARD — Comprehensive Antibiotic Resistance Database",
            "source": "CARD, McMaster University",
            "url": "https://card.mcmaster.ca/latest/data",
            "version": "test release",
        }
        docs = load_card_tsv(path, provenance, "file:aro_index.tsv")
        assert len(docs) == 2
        first = docs[0]
        assert first.metadata["provenance_id"] == "file:aro_index.tsv"
        assert first.metadata["source_type"] == "card"
        assert first.metadata["category"] == "mechanism"
        assert first.metadata["entry_name"] == "TEM-1"
        assert first.metadata["aro_accession"] == "ARO:3000001"
        assert first.metadata["drug_class"] == "penam"
        assert "TEM-1" in first.page_content
        assert "antibiotic inactivation" in first.page_content
        assert "ARO:3000001" in first.page_content
        assert docs[1].metadata["entry_name"] == "NDM-1"
        assert "carbapenem" in docs[1].page_content

    def test_load_card_tsv_missing_columns_raises(self, tmp_path):
        path = _write_csv(tmp_path / "bad.tsv", ["ARO Name"], [["TEM-1"]], sep="\t")
        with pytest.raises(DocumentIngestionError, match="missing required columns"):
            load_card_tsv(path, VALID_PROVENANCE, "file:bad.tsv")

    def test_load_card_tsv_no_entries_raises(self, tmp_path):
        path = _write_csv(tmp_path / "empty.tsv", self.HEADER, [], sep="\t")
        with pytest.raises(DocumentIngestionError, match="contained no entries"):
            load_card_tsv(path, VALID_PROVENANCE, "file:empty.tsv")


class TestRawDocsDirectory:
    def test_ingest_raw_docs_dir_with_sidecars(self, tmp_path):
        raw = tmp_path / "raw_docs"
        raw.mkdir()

        html_file = raw / "who.html"
        html_file.write_text(
            "<html><head><title>WHO AMR</title></head><body>"
            "<p>Antimicrobial resistance guidance for Escherichia coli.</p>"
            "</body></html>",
            encoding="utf-8",
        )
        _sidecar(
            html_file,
            {
                "title": "WHO AMR Fact Sheet",
                "source": "World Health Organization (WHO)",
                "url": "https://who.int/amr",
                "category": "guideline",
            },
        )

        card_file = raw / "aro_index.tsv"
        _write_csv(card_file, TestCardIngestion.HEADER, TestCardIngestion.ROWS, sep="\t")
        _sidecar(
            card_file,
            {
                "title": "CARD aro_index.tsv",
                "source": "CARD, McMaster University",
                "url": "https://card.mcmaster.ca/latest/data",
                "category": "mechanism",
            },
        )

        # Non-document / unsupported files are ignored/skipped, sidecars never
        # become documents.
        (raw / "notes.bin").write_bytes(b"\x00\x01")
        (raw / "archive.json").write_text("{}", encoding="utf-8")

        docs, manifests = ingest_raw_docs_dir(raw, chunk_size=200, chunk_overlap=20)
        assert len(manifests) == 2
        assert {m["file"] for m in manifests} == {"who.html", "aro_index.tsv"}
        assert sum(m["chunks"] for m in manifests) == len(docs)
        assert all(d.metadata.get("provenance_id") for d in docs)
        assert all("meta.json" not in (d.metadata.get("provenance_id") or "") for d in docs)

        sources = summarize_sources(docs)
        assert len(sources) == 2
        assert sum(s["chunk_count"] for s in sources) == len(docs)
        categories = {c for s in sources for c in s["categories"]}
        assert categories == {"guideline", "mechanism"}
        # Sorted deterministically by (source, title)
        assert sources == sorted(
            sources, key=lambda s: (s.get("source") or "", s.get("title") or "")
        )

    def test_missing_provenance_in_raw_docs_raises(self, tmp_path):
        raw = tmp_path / "raw_docs"
        raw.mkdir()
        (raw / "stray.txt").write_text("no sidecar", encoding="utf-8")
        with pytest.raises(ProvenanceError):
            ingest_raw_docs_dir(raw)

    def test_unsupported_tsv_raises(self, tmp_path):
        raw = tmp_path / "raw_docs"
        raw.mkdir()
        tsv = raw / "data.tsv"
        _write_csv(tsv, ["col_a", "col_b"], [["1", "2"]], sep="\t")
        _sidecar(tsv, {"title": "Unknown TSV", "source": "Test"})
        with pytest.raises(DocumentIngestionError, match="Unsupported TSV"):
            ingest_raw_docs_dir(raw)

    def test_missing_raw_docs_dir_returns_empty(self, tmp_path):
        assert ingest_raw_docs_dir(tmp_path / "does-not-exist") == ([], [])


# ── Dataset validation ────────────────────────────────────────────────────────


class TestSusceptibilityParsing:
    @pytest.mark.parametrize(
        "value,expected",
        [
            (1, 1),
            (1.0, 1),
            ("1", 1),
            ("R", 1),
            ("resistant", 1),
            ("Resistant", 1),
            (True, 1),
            (0, 0),
            (0.0, 0),
            ("0", 0),
            ("S", 0),
            ("susceptible", 0),
            ("Susceptible", 0),
            (False, 0),
            (None, None),
            ("", None),
            ("NA", None),
            ("n/a", None),
            ("nan", None),
            ("none", None),
            ("null", None),
            ("?", None),
            (float("nan"), None),
        ],
    )
    def test_valid_labels(self, value, expected):
        assert parse_susceptibility_value(value) == expected

    @pytest.mark.parametrize("value", [2, -1, "maybe", "I", 1.5])
    def test_invalid_labels_raise(self, value):
        with pytest.raises(ValueError, match="invalid susceptibility label"):
            parse_susceptibility_value(value)


class TestDatasetValidation:
    def test_valid_dataset_produces_stats_documents(self, tmp_path):
        path = _write_csv(
            tmp_path / "amr.csv",
            ["Souches"] + AB,
            [
                _row("Escherichia coli", {"AMX/AMP": 1}),
                _row("escherichia coli", {"IPM": 1}),
                _row(
                    "Klebsiella pneumoniae",
                    {"AMX/AMP": 1, "IPM": 1, "colistine": "R"},
                ),
            ],
        )
        docs, summary = validate_amr_dataset(path, VALID_PROVENANCE)

        assert len(docs) == 2 * len(AB) == 30
        assert summary["rows_total"] == 3
        assert summary["rows_with_missing_labels"] == 0
        assert summary["species"] == ["escherichia coli", "klebsiella pneumoniae"]
        assert summary["stat_documents"] == 30
        assert all(v == 0 for v in summary["missing_values_by_antibiotic"].values())

        by_key = {(d.metadata["organism"], d.metadata["antibiotic"]): d for d in docs}
        amx_ec = by_key[("escherichia coli", "AMX/AMP")]
        assert amx_ec.metadata["valid_records"] == 2
        assert amx_ec.metadata["resistant"] == 1
        assert amx_ec.metadata["susceptible"] == 1
        assert amx_ec.metadata["missing"] == 0
        assert amx_ec.metadata["source"] == "Test Clinical Lab"
        assert amx_ec.metadata["provenance_id"] == f"dataset:amr.csv:Test Clinical Lab"
        assert "50.0%" in amx_ec.page_content
        assert "Escherichia coli" in amx_ec.page_content
        assert "not a treatment guideline" in amx_ec.page_content

        ipm_ec = by_key[("escherichia coli", "IPM")]
        assert ipm_ec.metadata["valid_records"] == 2
        assert ipm_ec.metadata["resistant"] == 1
        assert ipm_ec.metadata["susceptible"] == 1

        kp_col = by_key[("klebsiella pneumoniae", "colistine")]
        assert kp_col.metadata["valid_records"] == 1
        assert kp_col.metadata["resistant"] == 1
        assert "100.0%" in kp_col.page_content

    def test_missing_labels_are_excluded_not_counted_susceptible(self, tmp_path):
        path = _write_csv(
            tmp_path / "amr.csv",
            ["Souches"] + AB,
            [
                _row("escherichia coli", {"AMX/AMP": "1"}),
                _row(
                    "escherichia coli",
                    {"AMX/AMP": "NA", **{ab: "S" for ab in AB if ab != "AMX/AMP"}},
                ),
            ],
        )
        docs, summary = validate_amr_dataset(path, VALID_PROVENANCE)
        assert summary["rows_with_missing_labels"] == 1
        assert summary["missing_values_by_antibiotic"]["AMX/AMP"] == 1
        by_key = {(d.metadata["organism"], d.metadata["antibiotic"]): d for d in docs}
        amx = by_key[("escherichia coli", "AMX/AMP")]
        assert amx.metadata["valid_records"] == 1
        assert amx.metadata["resistant"] == 1
        assert amx.metadata["susceptible"] == 0
        assert amx.metadata["missing"] == 1
        assert "1 missing/excluded" in amx.page_content
        ipm = by_key[("escherichia coli", "IPM")]
        assert ipm.metadata["valid_records"] == 2
        assert ipm.metadata["susceptible"] == 2

    def test_tsv_text_labels_and_species_alias(self, tmp_path):
        path = _write_csv(
            tmp_path / "amr.tsv",
            ["species"] + AB,
            [["E. coli", "R"] + ["S"] * (len(AB) - 1)],
            sep="\t",
        )
        docs, summary = validate_amr_dataset(path, VALID_PROVENANCE)
        assert summary["species"] == ["escherichia coli"]
        assert len(docs) == len(AB)
        by_key = {d.metadata["antibiotic"]: d for d in docs}
        assert by_key["AMX/AMP"].metadata["resistant"] == 1
        assert by_key["AMX/AMP"].metadata["susceptible"] == 0
        assert by_key["AMC"].metadata["susceptible"] == 1

    def test_one_hot_species_columns_supported(self, tmp_path):
        path = _write_csv(
            tmp_path / "amr.csv",
            ["Souches_escherichia coli", "Souches_klebsiella pneumoniae"] + AB,
            [
                [1, 0] + [0] * len(AB),
                [0, 1] + [1] + [0] * (len(AB) - 1),
            ],
        )
        docs, summary = validate_amr_dataset(path, VALID_PROVENANCE)
        assert summary["species"] == ["escherichia coli", "klebsiella pneumoniae"]
        assert len(docs) == 2 * len(AB)
        by_key = {(d.metadata["organism"], d.metadata["antibiotic"]): d for d in docs}
        assert by_key[("klebsiella pneumoniae", "AMX/AMP")].metadata["resistant"] == 1
        assert by_key[("escherichia coli", "AMX/AMP")].metadata["susceptible"] == 1

    def test_duplicate_rows_rejected(self, tmp_path):
        row = _row("escherichia coli", {"IPM": 1})
        path = _write_csv(tmp_path / "amr.csv", ["Souches"] + AB, [row, list(row)])
        with pytest.raises(DatasetValidationError, match="duplicate record"):
            validate_amr_dataset(path, VALID_PROVENANCE)

    def test_missing_species_rejected(self, tmp_path):
        path = _write_csv(tmp_path / "amr.csv", ["Souches"] + AB, [_row("")])
        with pytest.raises(DatasetValidationError, match="missing species"):
            validate_amr_dataset(path, VALID_PROVENANCE)

    def test_unsupported_species_rejected(self, tmp_path):
        path = _write_csv(
            tmp_path / "amr.csv", ["Souches"] + AB, [_row("Vibrio cholerae")]
        )
        with pytest.raises(DatasetValidationError, match="Unsupported bacterial species"):
            validate_amr_dataset(path, VALID_PROVENANCE)

    @pytest.mark.parametrize("bad_value", ["maybe", 2, -1])
    def test_invalid_susceptibility_label_rejected(self, tmp_path, bad_value):
        path = _write_csv(
            tmp_path / "amr.csv",
            ["Souches"] + AB,
            [_row("escherichia coli", {"AMC": bad_value})],
        )
        with pytest.raises(DatasetValidationError, match="invalid susceptibility label"):
            validate_amr_dataset(path, VALID_PROVENANCE)

    def test_missing_antibiotic_column_rejected(self, tmp_path):
        path = _write_csv(
            tmp_path / "amr.csv",
            ["Souches"] + AB[:-1],
            [["escherichia coli"] + [0] * (len(AB) - 1)],
        )
        with pytest.raises(
            DatasetValidationError, match="missing required antibiotic columns: colistine"
        ):
            validate_amr_dataset(path, VALID_PROVENANCE)

    def test_antibiotic_with_all_missing_values_rejected(self, tmp_path):
        row = _row(
            "escherichia coli",
            {"colistine": "NA", **{ab: 0 for ab in AB if ab != "colistine"}},
        )
        path = _write_csv(tmp_path / "amr.csv", ["Souches"] + AB, [row])
        with pytest.raises(
            DatasetValidationError, match="no valid susceptibility values"
        ):
            validate_amr_dataset(path, VALID_PROVENANCE)

    def test_duplicate_column_names_after_trim_rejected(self, tmp_path):
        header = ["Souches"] + AB + [" AMC"]
        path = _write_csv(
            tmp_path / "amr.csv", header, [_row("escherichia coli") + [0]]
        )
        with pytest.raises(DatasetValidationError, match="duplicate column names"):
            validate_amr_dataset(path, VALID_PROVENANCE)

    def test_mixed_species_representations_rejected(self, tmp_path):
        header = ["Souches", "Souches_escherichia coli"] + AB
        path = _write_csv(
            tmp_path / "amr.csv",
            header,
            [["escherichia coli", 1] + [0] * len(AB)],
        )
        with pytest.raises(DatasetValidationError, match="both an explicit species column"):
            validate_amr_dataset(path, VALID_PROVENANCE)

    def test_missing_species_representation_rejected(self, tmp_path):
        path = _write_csv(tmp_path / "amr.csv", AB, [[0] * len(AB)])
        with pytest.raises(DatasetValidationError, match="must include a species column"):
            validate_amr_dataset(path, VALID_PROVENANCE)

    @pytest.mark.parametrize("active", [[1, 1], [0, 0]])
    def test_one_hot_requires_exactly_one_active_species(self, tmp_path, active):
        path = _write_csv(
            tmp_path / "amr.csv",
            ["Souches_escherichia coli", "Souches_klebsiella pneumoniae"] + AB,
            [active + [0] * len(AB)],
        )
        with pytest.raises(DatasetValidationError, match="exactly one active species"):
            validate_amr_dataset(path, VALID_PROVENANCE)

    def test_one_hot_invalid_value_and_unsupported_column_rejected(self, tmp_path):
        bad_value = _write_csv(
            tmp_path / "bad_value.csv",
            ["Souches_escherichia coli"] + AB,
            [[2] + [0] * len(AB)],
        )
        with pytest.raises(DatasetValidationError, match="invalid one-hot value"):
            validate_amr_dataset(bad_value, VALID_PROVENANCE)

        bad_species = _write_csv(
            tmp_path / "bad_species.csv",
            ["Souches_vibrio cholerae"] + AB,
            [[1] + [0] * len(AB)],
        )
        with pytest.raises(DatasetValidationError, match="Unsupported species in column"):
            validate_amr_dataset(bad_species, VALID_PROVENANCE)

        dup_species = _write_csv(
            tmp_path / "dup_species.csv",
            ["Souches_escherichia coli", "Souches_Escherichia coli"] + AB,
            [[1, 0] + [0] * len(AB)],
        )
        with pytest.raises(DatasetValidationError, match="Duplicate species columns"):
            validate_amr_dataset(dup_species, VALID_PROVENANCE)

    def test_dataset_requires_provenance_and_data_rows(self, tmp_path):
        valid = _write_csv(
            tmp_path / "amr.csv", ["Souches"] + AB, [_row("escherichia coli")]
        )
        with pytest.raises(ProvenanceError, match="requires provenance"):
            validate_amr_dataset(valid, {"title": "T", "source": " "})

        empty = _write_csv(tmp_path / "empty.csv", ["Souches"] + AB, [])
        with pytest.raises(DatasetValidationError, match="no data rows"):
            validate_amr_dataset(empty, VALID_PROVENANCE)

        with pytest.raises(DatasetValidationError, match="not found"):
            validate_amr_dataset(tmp_path / "missing.csv", VALID_PROVENANCE)


# ── Index metadata validation ─────────────────────────────────────────────────


def _valid_metadata(**overrides) -> dict:
    metadata = {
        "schema_version": 1,
        "built_at": "2026-01-01T00:00:00+00:00",
        "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
        "embedding_normalized": True,
        "chunk_count": 3,
        "document_count": 1,
        "sources": [
            {
                "provenance_id": "file:test.txt",
                "title": "Test source",
                "source": "Test org",
                "url": "https://example.org",
                "chunk_count": 3,
            }
        ],
    }
    metadata.update(overrides)
    return metadata


def _write_temp_index(directory: Path, metadata: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "index.faiss").write_bytes(b"faiss-placeholder")
    (directory / "index.pkl").write_bytes(b"pickle-placeholder")
    write_index_metadata(directory, metadata)
    return directory


class TestIndexValidation:
    def test_missing_directory_raises(self, tmp_path):
        with pytest.raises(RAGIndexUnavailableError, match="directory not found"):
            validate_index(tmp_path / "missing")

    def test_missing_index_files_raises(self, tmp_path):
        directory = tmp_path / "index"
        directory.mkdir()
        write_index_metadata(directory, _valid_metadata())
        with pytest.raises(RAGIndexUnavailableError, match="missing or empty"):
            validate_index(directory)

    def test_missing_metadata_raises(self, tmp_path):
        directory = tmp_path / "index"
        directory.mkdir()
        (directory / "index.faiss").write_bytes(b"x")
        (directory / "index.pkl").write_bytes(b"x")
        with pytest.raises(RAGIndexUnavailableError, match="metadata not found"):
            validate_index(directory)

    def test_malformed_metadata_raises(self, tmp_path):
        directory = tmp_path / "index"
        directory.mkdir()
        (directory / "index.faiss").write_bytes(b"x")
        (directory / "index.pkl").write_bytes(b"x")
        (directory / "index_metadata.json").write_text("{bad", encoding="utf-8")
        with pytest.raises(RAGIndexUnavailableError, match="could not be parsed"):
            validate_index(directory)

    @pytest.mark.parametrize(
        "overrides,match",
        [
            ({"schema_version": 999}, "schema version"),
            ({"embedding_model": ""}, "embedding_model"),
            ({"chunk_count": 0}, "no indexed chunks"),
            ({"chunk_count": "many"}, "no indexed chunks"),
            ({"sources": []}, "source provenance"),
        ],
    )
    def test_invalid_metadata_rejected(self, tmp_path, overrides, match):
        directory = _write_temp_index(tmp_path / "index", _valid_metadata(**overrides))
        with pytest.raises(RAGIndexUnavailableError, match=match):
            validate_index(directory)

    def test_valid_index_and_status(self, tmp_path):
        directory = _write_temp_index(tmp_path / "index", _valid_metadata())
        metadata = validate_index(directory)
        assert metadata["chunk_count"] == 3
        status = index_status(directory)
        assert status["available"] is True
        assert status["chunk_count"] == 3
        assert status["embedding_model"] == "sentence-transformers/all-MiniLM-L6-v2"
        assert status["error"] is None

        missing_status = index_status(tmp_path / "missing")
        assert missing_status["available"] is False
        assert "directory not found" in missing_status["error"]

    def test_committed_real_index_metadata_is_valid_and_provenanced(self):
        """The tracked production index must be the real, multi-source build."""
        index_dir = BACKEND_DIR / "data" / "faiss_amr_index"
        metadata = validate_index(index_dir)
        assert metadata["schema_version"] == 1
        assert metadata["embedding_model"] == "sentence-transformers/all-MiniLM-L6-v2"
        assert metadata["chunk_count"] > 0
        assert metadata["document_count"] == 3
        sources = metadata["sources"]
        assert len(sources) == 3
        assert sum(source["chunk_count"] for source in sources) == metadata["chunk_count"]
        joined = " ".join(
            f"{source.get('title', '')} {source.get('source', '')}" for source in sources
        ).lower()
        assert "card" in joined
        assert "who" in joined
        assert "eucast" in joined
        for source in sources:
            assert source.get("title")
            assert source.get("source")
            assert source.get("url")
            assert source.get("chunk_count", 0) > 0


# ── Retrieval with isolated fake embeddings ───────────────────────────────────


class FakeEmbeddings(Embeddings):
    """Deterministic hash bag-of-words embeddings; unit tests only."""

    def __init__(self, dimension: int = 32):
        self.dimension = dimension

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        tokens = re.findall(r"[a-z0-9]+", text.lower()) or ["empty"]
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimension
            vector[index] += 1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    def embed_documents(self, texts):
        return [self._embed(text) for text in texts]

    def embed_query(self, text):
        return self._embed(text)


@pytest.fixture
def fake_index(tmp_path, monkeypatch):
    """Build a temporary FAISS index with fake embeddings (never production)."""
    import langchain_huggingface
    from langchain_community.vectorstores import FAISS

    card_meta = {
        "provenance_id": "file:aro_index.tsv",
        "title": "CARD — Comprehensive Antibiotic Resistance Database (aro_index.tsv)",
        "source": "CARD, McMaster University",
        "source_type": "card",
        "category": "mechanism",
        "url": "https://card.mcmaster.ca/latest/data",
        "publication": "CARD database",
        "version": "CARD latest release retrieved 2026-01-01",
        "entry_name": "NDM-1",
        "chunk_index": 0,
    }
    who_meta = {
        "provenance_id": "file:who.html",
        "title": "Antimicrobial resistance — WHO Fact sheet",
        "source": "World Health Organization (WHO)",
        "source_type": "html",
        "category": "guideline",
        "url": "https://who.int/news-room/fact-sheets/detail/antimicrobial-resistance",
        "version": "Web page retrieved 2026-01-01",
        "chunk_index": 0,
    }
    eucast_meta = {
        "provenance_id": "file:eucast.html",
        "title": "EUCAST — Clinical Breakpoint Tables (overview page)",
        "source": "EUCAST (European Committee on Antimicrobial Susceptibility Testing)",
        "source_type": "html",
        "category": "guideline",
        "url": "https://www.eucast.org/clinical_breakpoints",
        "version": "Web page retrieved 2026-01-01",
        "chunk_index": 0,
    }
    docs = [
        Document(
            page_content=(
                "CARD antimicrobial resistance entry: NDM-1. AMR gene family: "
                "NDM beta-lactamase. Drug class affected: carbapenem. Resistance "
                "mechanism: antibiotic inactivation. NDM-1 carbapenemase hydrolyzes "
                "meropenem and imipenem."
            ),
            metadata=dict(card_meta),
        ),
        Document(
            page_content=(
                "WHO guideline: Escherichia coli bloodstream infections require "
                "susceptibility testing; carbapenem resistance is a critical concern."
            ),
            metadata=dict(who_meta),
        ),
        Document(
            page_content=(
                "EUCAST overview: Klebsiella pneumoniae is a priority pathogen for "
                "carbapenem resistant Enterobacteriaceae."
            ),
            metadata=dict(eucast_meta),
        ),
    ]
    # Ensure FAISS never sees k > number of vectors (candidate_k is 24).
    for i in range(25):
        docs.append(
            Document(
                page_content=f"Filler laboratory reference entry number {i}.",
                metadata={
                    "provenance_id": "file:filler.txt",
                    "title": "Filler reference",
                    "source": "Unit test filler",
                    "source_type": "filler",
                    "category": "filler",
                    "chunk_index": i,
                },
            )
        )

    index_dir = tmp_path / "faiss_index"
    index_dir.mkdir()
    store = FAISS.from_documents(docs, FakeEmbeddings())
    store.save_local(str(index_dir))
    metadata = {
        "schema_version": 1,
        "built_at": "2026-01-01T00:00:00+00:00",
        "embedding_model": settings.EMBEDDING_MODEL,
        "embedding_normalized": True,
        "chunk_size": 800,
        "chunk_overlap": 100,
        "chunk_count": len(docs),
        "document_count": 4,
        "sources": summarize_sources(docs),
    }
    write_index_metadata(index_dir, metadata)

    seen_kwargs: list[dict] = []

    def fake_hf_embeddings(**kwargs):
        seen_kwargs.append(kwargs)
        return FakeEmbeddings()

    monkeypatch.setattr(
        langchain_huggingface, "HuggingFaceEmbeddings", fake_hf_embeddings
    )
    rag._build_retrievers_and_parser.cache_clear()
    try:
        yield SimpleNamespace(index_dir=index_dir, seen_kwargs=seen_kwargs)
    finally:
        rag._build_retrievers_and_parser.cache_clear()


class TestRetrieval:
    def test_retrieves_provenanced_chunks_and_uses_hf_token_false(self, fake_index):
        results = rag.retrieve_documents(
            "NDM-1 carbapenemase meropenem",
            index_dir=str(fake_index.index_dir),
        )
        assert results, "expected at least one retrieved chunk"
        assert len(results) <= 4
        assert all(
            set(item) == {"content", "metadata", "relevance", "score"}
            for item in results
        )
        assert all(item["relevance"] >= rag.MIN_RELEVANCE_SCORE for item in results)
        assert [item["score"] for item in results] == sorted(
            [item["score"] for item in results], reverse=True
        )
        assert any(
            item["metadata"].get("provenance_id") == "file:aro_index.tsv"
            for item in results
        )
        card_hit = next(
            item
            for item in results
            if item["metadata"].get("provenance_id") == "file:aro_index.tsv"
        )
        assert "NDM-1" in card_hit["content"]
        assert card_hit["metadata"]["source"] == "CARD, McMaster University"

        # The retrieval loader must pass token=False for public HF models when
        # no explicit HF token env var is configured.
        assert fake_index.seen_kwargs == [
            {
                "model_name": settings.EMBEDDING_MODEL,
                "encode_kwargs": {"normalize_embeddings": True},
                "model_kwargs": {"token": False},
            }
        ]

    def test_explicit_hf_token_env_is_honored(self, fake_index, monkeypatch):
        monkeypatch.setenv("HF_TOKEN", "hf_fake_unit_test_token")
        rag._build_retrievers_and_parser.cache_clear()
        rag.retrieve_documents("meropenem", index_dir=str(fake_index.index_dir))
        assert fake_index.seen_kwargs[-1]["model_kwargs"] == {}

    def test_metadata_filter_is_applied_to_retrieval(self, fake_index):
        card_only = rag.retrieve_documents(
            "carbapenemase meropenem",
            index_dir=str(fake_index.index_dir),
            metadata_filter={"source_type": "card"},
        )
        assert card_only
        assert all(item["metadata"]["source_type"] == "card" for item in card_only)

        guidelines = rag.retrieve_documents(
            "Escherichia coli susceptibility testing",
            index_dir=str(fake_index.index_dir),
            metadata_filter={"source_type": {"$in": ["html"]}},
        )
        assert guidelines
        assert all(item["metadata"]["source_type"] == "html" for item in guidelines)

        no_match = rag.retrieve_documents(
            "carbapenemase",
            index_dir=str(fake_index.index_dir),
            metadata_filter={"source_type": "pdf"},
        )
        assert no_match == []

    def test_low_relevance_and_blank_queries_return_no_evidence(self, fake_index):
        assert rag.retrieve_documents("   ", index_dir=str(fake_index.index_dir)) == []
        assert rag.retrieve_documents("", index_dir=str(fake_index.index_dir)) == []
        # Threshold above the maximum possible relevance (1.0) + a query with
        # no lexical BM25 matches means no evidence may be returned.
        assert (
            rag.retrieve_documents(
                "zzzznonexistenttoken",
                index_dir=str(fake_index.index_dir),
                min_relevance=1.01,
            )
            == []
        )

    def test_embedding_model_mismatch_rejected(self, tmp_path):
        directory = _write_temp_index(
            tmp_path / "mismatch_index",
            _valid_metadata(embedding_model="some/other-embedding-model"),
        )
        rag._build_retrievers_and_parser.cache_clear()
        try:
            with pytest.raises(
                RAGIndexUnavailableError, match="does not match configured EMBEDDING_MODEL"
            ):
                rag._build_retrievers_and_parser(str(directory))
        finally:
            rag._build_retrievers_and_parser.cache_clear()

    @pytest.mark.parametrize(
        "metadata,filter_value,expected",
        [
            ({"source_type": "card"}, None, True),
            ({"source_type": "card"}, {"source_type": "card"}, True),
            ({"source_type": "card"}, {"source_type": "html"}, False),
            ({"source_type": "card"}, {"source_type": {"$in": ["card", "html"]}}, True),
            ({"source_type": "card"}, {"source_type": {"$in": ["pdf"]}}, False),
            ({"source_type": "card"}, {"source_type": ["card", "html"]}, True),
            ({"source_type": "card"}, {"source_type": ["pdf"]}, False),
            ({}, {"source_type": "card"}, False),
        ],
    )
    def test_matches_filter(self, metadata, filter_value, expected):
        assert rag._matches_filter(metadata, filter_value) is expected


# ── Citations, prompt grounding and no-evidence behavior ─────────────────────


class TestGroundingAndCitations:
    def test_format_source_citation_guideline_and_card(self):
        guideline = {
            "title": "WHO AMR Fact Sheet",
            "source": "WHO",
            "version": "Retrieved 2026-01-01",
            "url": "https://who.int/amr",
        }
        assert (
            rag.format_source_citation(guideline)
            == "WHO AMR Fact Sheet — WHO — Retrieved 2026-01-01 (https://who.int/amr)"
        )
        deduped = {"title": "WHO", "source": "WHO", "url": "https://who.int/amr"}
        assert rag.format_source_citation(deduped) == "WHO (https://who.int/amr)"

        card = {
            "source_type": "card",
            "entry_name": "NDM-1",
            "title": "CARD — aro_index.tsv",
            "source": "CARD, McMaster University",
            "publication": "CARD database",
            "url": "https://card.mcmaster.ca/latest/data",
        }
        citation = rag.format_source_citation(card)
        assert citation.startswith(
            "CARD — NDM-1 — CARD, McMaster University — CARD database"
        )
        assert citation.endswith("(https://card.mcmaster.ca/latest/data)")

    def test_dedupe_citations(self):
        chunk_meta = {
            "source_type": "card",
            "entry_name": "NDM-1",
            "source": "CARD, McMaster University",
            "url": "https://card.mcmaster.ca/latest/data",
        }
        chunks = [
            {"metadata": chunk_meta},
            {"metadata": dict(chunk_meta)},
            {"metadata": {"title": "WHO", "source": "WHO", "url": "https://who.int"}},
        ]
        citations = rag._dedupe_citations(chunks)
        assert len(citations) == 2
        assert citations[0].startswith("CARD — NDM-1")
        assert citations[1] == "WHO (https://who.int)"

    @pytest.fixture
    def fake_bundle(self, monkeypatch):
        bundle = SimpleNamespace(
            parser=PydanticOutputParser(pydantic_object=rag.AMRLLMOutput)
        )
        monkeypatch.setattr(
            rag,
            "_build_retrievers_and_parser",
            lambda index_dir=None: bundle,
        )
        return bundle

    def test_generate_suggestions_grounded_calls_llm_with_retrieved_evidence(
        self, fake_bundle, monkeypatch
    ):
        card_meta = {
            "source_type": "card",
            "entry_name": "NDM-1",
            "title": "CARD — aro_index.tsv",
            "source": "CARD, McMaster University",
            "url": "https://card.mcmaster.ca/latest/data",
        }
        who_meta = {
            "source_type": "html",
            "title": "WHO AMR Fact Sheet",
            "source": "World Health Organization (WHO)",
            "version": "Retrieved 2026-01-01",
            "url": "https://who.int/amr",
        }
        chunks = [
            {
                "content": "NDM-1 hydrolyzes carbapenems including meropenem.",
                "metadata": card_meta,
                "relevance": 0.9,
                "score": 0.03,
            },
            {
                "content": "NDM-1 is a metallo-beta-lactamase enzyme.",
                "metadata": dict(card_meta),
                "relevance": 0.8,
                "score": 0.02,
            },
            {
                "content": "WHO recommends susceptibility testing before treatment.",
                "metadata": who_meta,
                "relevance": 0.7,
                "score": 0.01,
            },
        ]
        captured = {}

        def fake_retrieve(query, *, k=4, metadata_filter=None, index_dir=None, min_relevance=None):
            captured.update(
                query=query, k=k, metadata_filter=metadata_filter, index_dir=index_dir
            )
            return chunks

        class FakeChain:
            def invoke(self, payload):
                captured["payload"] = payload
                return rag.AMRLLMOutput(
                    explanation="Grounded explanation using retrieved evidence.",
                    suggestions=["Meropenem (IPM)"],
                )

        def fake_make_chain(llm, parser):
            captured["parser"] = parser
            return FakeChain()

        def fake_failover(call_fn, *, temperature, purpose):
            captured["temperature"] = temperature
            captured["purpose"] = purpose
            return call_fn(object())

        monkeypatch.setattr(rag, "retrieve_documents", fake_retrieve)
        monkeypatch.setattr(rag, "_make_chain", fake_make_chain)
        monkeypatch.setattr(rag, "invoke_with_failover", fake_failover)

        result = rag.generate_suggestions(
            species="escherichia coli",
            prediction="Overall: Resistant. Resistant to: IPM.",
            top_features={"num__Age": 0.2},
            local_stats="Local database (1 recorded cases): 100% Resistant.",
            metadata_filter={"category": "mechanism"},
        )

        assert result.explanation == "Grounded explanation using retrieved evidence."
        assert result.suggestions == ["Meropenem (IPM)"]
        assert len(result.sources) == 2
        assert result.sources[0].startswith("CARD — NDM-1")
        assert "WHO AMR Fact Sheet" in result.sources[1]

        assert captured["k"] == 4
        assert captured["metadata_filter"] == {"category": "mechanism"}
        assert "Escherichia coli" in captured["query"]
        assert "Overall: Resistant" in captured["query"]
        assert captured["temperature"] == 0.0
        assert captured["purpose"] == "RAG"

        payload = captured["payload"]
        assert payload["species"] == "Escherichia coli"
        assert payload["prediction"] == "Overall: Resistant. Resistant to: IPM."
        assert payload["local_stats"].startswith("Local database")
        assert "[1] CARD — NDM-1" in payload["context"]
        assert "NDM-1 hydrolyzes carbapenems including meropenem." in payload["context"]
        assert "[3] WHO AMR Fact Sheet" in payload["context"]
        assert payload["format_instructions"]
        assert captured["parser"] is fake_bundle.parser

    def test_generate_suggestions_without_evidence_does_not_call_llm(
        self, fake_bundle, monkeypatch
    ):
        monkeypatch.setattr(rag, "retrieve_documents", lambda *a, **k: [])

        def fail_if_called(*_args, **_kwargs):
            raise AssertionError("LLM must not be called without retrieved evidence")

        monkeypatch.setattr(rag, "invoke_with_failover", fail_if_called)

        result = rag.generate_suggestions(
            species="escherichia coli",
            prediction="Overall: Resistant.",
            top_features={},
            local_stats="",
        )
        assert "No sufficiently relevant documents" in result.explanation
        assert "consult a physician" in result.explanation
        assert result.suggestions == []
        assert result.sources == []
