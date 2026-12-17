# scripts/build_index.py
"""Build the FAISS RAG index from verified source documents.

Sources are read from backend/data/raw_docs (PDF/HTML/TXT/MD and CARD's
aro_index.tsv) plus any explicitly supplied validated AMR datasets
(``--dataset path.csv`` with a ``path.csv.meta.json`` provenance sidecar).

Use ``--fetch`` to download public WHO/EUCAST overview pages and the CARD
data release into raw_docs with provenance sidecars.  Never inserts dummy
documents: building fails if no valid documents are available.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.config import settings  # noqa: E402
from services.rag_ingest import (  # noqa: E402
    DocumentIngestionError,
    DatasetValidationError,
    ProvenanceError,
    ingest_raw_docs_dir,
    load_provenance,
    summarize_sources,
    utc_now_iso,
    validate_amr_dataset,
)
from services.rag_index import (  # noqa: E402
    METADATA_SCHEMA_VERSION,
    get_index_dir,
    get_raw_docs_dir,
    write_index_metadata,
)

logger = logging.getLogger(__name__)

WHO_FACT_SHEET_URL = "https://www.who.int/news-room/fact-sheets/detail/antimicrobial-resistance"
CARD_DATA_URL = "https://card.mcmaster.ca/latest/data"
CARD_HOME_URL = "https://card.mcmaster.ca/"
EUCAST_BREAKPOINTS_URL = "https://www.eucast.org/clinical_breakpoints"


def _http_get(url: str, timeout: int = 120) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; SmartAMR-index-builder/1.0)"
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _write_sidecar(path: Path, metadata: dict) -> None:
    _write_atomic(
        path.with_name(path.name + ".meta.json"),
        json.dumps(metadata, indent=2, ensure_ascii=False).encode("utf-8"),
    )


def fetch_public_sources(raw_docs_dir: Path) -> list[str]:
    """Download public reference pages/data into raw_docs with provenance."""
    raw_docs_dir.mkdir(parents=True, exist_ok=True)
    fetched: list[str] = []
    today = datetime.now(timezone.utc).date().isoformat()
    ingested_at = utc_now_iso()

    who_path = raw_docs_dir / "who_amr_fact_sheet.html"
    if not who_path.exists():
        logger.info("[FETCH] Downloading WHO AMR fact sheet")
        _write_atomic(who_path, _http_get(WHO_FACT_SHEET_URL, timeout=60))
        _write_sidecar(
            who_path,
            {
                "title": "Antimicrobial resistance — WHO Fact sheet",
                "source": "World Health Organization (WHO)",
                "url": WHO_FACT_SHEET_URL,
                "publication": "WHO Fact sheet",
                "version": f"Web page retrieved {today}",
                "ingested_at": ingested_at,
                "category": "guideline",
                "license_note": (
                    "WHO content is subject to WHO terms of use; verify reuse "
                    "permissions before redistribution."
                ),
            },
        )
    fetched.append(str(who_path))

    card_tsv = raw_docs_dir / "aro_index.tsv"
    if not card_tsv.exists():
        logger.info("[FETCH] Downloading CARD latest data release")
        archive_bytes = _http_get(CARD_DATA_URL, timeout=180)
        with tempfile.NamedTemporaryFile(delete=False, suffix=".tar.bz2") as tmp:
            tmp.write(archive_bytes)
            tmp_path = Path(tmp.name)
        try:
            with tarfile.open(tmp_path, "r:bz2") as tar:
                member = None
                for candidate in tar.getmembers():
                    if candidate.name.endswith("aro_index.tsv"):
                        member = candidate
                        break
                if member is None:
                    raise DocumentIngestionError(
                        "CARD archive did not contain aro_index.tsv."
                    )
                extracted = tar.extractfile(member)
                if extracted is None:
                    raise DocumentIngestionError(
                        "Could not extract aro_index.tsv from CARD archive."
                    )
                _write_atomic(card_tsv, extracted.read())
        finally:
            try:
                tmp_path.unlink()
            except OSError:
                pass
        _write_sidecar(
            card_tsv,
            {
                "title": "CARD — Comprehensive Antibiotic Resistance Database (aro_index.tsv)",
                "source": "CARD, McMaster University",
                "url": CARD_DATA_URL,
                "publication": "CARD database",
                "version": f"CARD latest release retrieved {today}",
                "ingested_at": ingested_at,
                "category": "mechanism",
                "license_note": (
                    "CARD data is made available by McMaster University for "
                    "academic/non-commercial use with attribution; verify license "
                    "terms before redistribution."
                ),
            },
        )
    fetched.append(str(card_tsv))

    eucast_path = raw_docs_dir / "eucast_clinical_breakpoints.html"
    if not eucast_path.exists():
        logger.info("[FETCH] Downloading EUCAST clinical breakpoints overview page")
        _write_atomic(eucast_path, _http_get(EUCAST_BREAKPOINTS_URL, timeout=60))
        _write_sidecar(
            eucast_path,
            {
                "title": "EUCAST — Clinical Breakpoint Tables (overview page)",
                "source": "EUCAST (European Committee on Antimicrobial Susceptibility Testing)",
                "url": EUCAST_BREAKPOINTS_URL,
                "publication": "EUCAST Clinical Breakpoint Tables web page",
                "version": f"Web page retrieved {today}",
                "ingested_at": ingested_at,
                "category": "guideline",
                "license_note": (
                    "Only the public overview page is fetched. EUCAST breakpoint "
                    "tables/PDFs have usage restrictions; supply locally obtained "
                    "copies via raw_docs with provenance metadata if permitted."
                ),
            },
        )
    fetched.append(str(eucast_path))
    return fetched


def build_index(
    *,
    raw_docs_dir: Path,
    index_dir: Path,
    dataset_paths: list[Path] | None = None,
    fetch: bool = False,
    chunk_size: int = 800,
    chunk_overlap: int = 100,
) -> dict:
    if fetch:
        fetch_public_sources(raw_docs_dir)

    docs, manifests = ingest_raw_docs_dir(
        raw_docs_dir, chunk_size=chunk_size, chunk_overlap=chunk_overlap
    )
    dataset_summaries: list[dict] = []

    for dataset_path in dataset_paths or []:
        provenance = load_provenance(
            dataset_path, raw_docs_dir, required=True
        )
        dataset_docs, summary = validate_amr_dataset(
            dataset_path, provenance, raw_docs_dir=raw_docs_dir
        )
        docs.extend(dataset_docs)
        dataset_summaries.append(summary)

    if not docs:
        raise RuntimeError(
            "No valid documents found to index. Refusing to create a dummy index. "
            "Place source documents in raw_docs/ (or run with --fetch) and retry."
        )

    from langchain_huggingface import HuggingFaceEmbeddings
    from langchain_community.vectorstores import FAISS

    embedding_model = settings.EMBEDDING_MODEL
    logger.info(
        "[BUILD] Embedding %d chunks with %s", len(docs), embedding_model
    )
    # Ignore any stale cached Hugging Face token for public models; an expired
    # cached OAuth token otherwise causes 401s on optional-file HEAD requests.
    model_kwargs = (
        {}
        if os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN")
        else {"token": False}
    )
    embeddings = HuggingFaceEmbeddings(
        model_name=embedding_model,
        encode_kwargs={"normalize_embeddings": True},
        model_kwargs=model_kwargs,
    )

    build_dir = index_dir.parent / f".{index_dir.name}.building"
    if build_dir.exists():
        shutil.rmtree(build_dir)

    try:
        vector_store = FAISS.from_documents(docs, embeddings)
        vector_store.save_local(str(build_dir))

        index_dir.mkdir(parents=True, exist_ok=True)
        for filename in ("index.faiss", "index.pkl"):
            os.replace(build_dir / filename, index_dir / filename)
    finally:
        if build_dir.exists():
            shutil.rmtree(build_dir, ignore_errors=True)

    sources = summarize_sources(docs)
    metadata = {
        "schema_version": METADATA_SCHEMA_VERSION,
        "built_at": utc_now_iso(),
        "embedding_model": embedding_model,
        "embedding_normalized": True,
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
        "chunk_count": len(docs),
        "document_count": len(manifests) + len(dataset_summaries),
        "sources": sources,
        "dataset_validation": dataset_summaries,
    }
    write_index_metadata(index_dir, metadata)
    return metadata


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the SmartAMR FAISS knowledge-base index."
    )
    parser.add_argument(
        "--raw-docs",
        type=Path,
        default=get_raw_docs_dir(),
        help="Directory containing PDF/HTML/TXT/MD/CARD TSV source documents",
    )
    parser.add_argument(
        "--index-dir",
        type=Path,
        default=get_index_dir(),
        help="Output directory for FAISS index and metadata",
    )
    parser.add_argument(
        "--dataset",
        action="append",
        default=[],
        type=Path,
        help=(
            "Validated AMR dataset CSV/TSV to ingest (repeatable). Requires a "
            "matching <dataset>.meta.json provenance sidecar."
        ),
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Download public WHO/EUCAST pages and CARD release into raw_docs",
    )
    parser.add_argument("--chunk-size", type=int, default=800)
    parser.add_argument("--chunk-overlap", type=int, default=100)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    metadata = build_index(
        raw_docs_dir=args.raw_docs,
        index_dir=args.index_dir,
        dataset_paths=args.dataset,
        fetch=args.fetch,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
    )

    print(f"FAISS index saved to: {args.index_dir}")
    print(f"Embedding model: {metadata['embedding_model']}")
    print(f"Indexed chunks: {metadata['chunk_count']}")
    print(f"Sources: {len(metadata['sources'])}")
    for source in metadata["sources"]:
        print(
            f"  - {source['title']} [{source['source']}] — "
            f"{source['chunk_count']} chunks"
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, DocumentIngestionError, DatasetValidationError, ProvenanceError) as exc:
        logging.getLogger(__name__).error("%s", exc)
        raise SystemExit(1)
