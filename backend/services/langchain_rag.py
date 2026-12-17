# services/langchain_rag.py
"""Guideline-grounded RAG suggestion pipeline.

Retrieval combines FAISS dense search over validated indexed documents with
BM25 lexical search, supports metadata filtering, rejects empty/low-relevance
retrieval rather than fabricating context, and returns deterministic source
citations alongside the LLM-generated explanation.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, List

from pydantic import BaseModel, Field

from core.config import settings
from core.llm_providers import invoke_with_failover
from core.species import species_display_name
from services.rag_index import RAGIndexUnavailableError, get_index_dir, validate_index

logger = logging.getLogger(__name__)

MIN_RELEVANCE_SCORE = float(os.getenv("RAG_MIN_RELEVANCE", "0.15"))
K_DENSE = 6
K_BM25 = 6
FUSION_DENSE_WEIGHT = 0.6
FUSION_BM25_WEIGHT = 0.4
_RRF_K = 60


class AMRLLMOutput(BaseModel):
    explanation: str = Field(
        description="2-3 sentence explanation of the resistance pattern grounded in retrieved evidence"
    )
    suggestions: List[str] = Field(
        description="2-4 antibiotic names likely to be effective, only if explicitly mentioned in retrieved evidence"
    )


class AMROutput(BaseModel):
    explanation: str
    suggestions: List[str]
    sources: List[str] = Field(default_factory=list)


@dataclass
class _RetrievalBundle:
    faiss_db: Any
    bm25_retriever: Any
    parser: Any
    metadata: dict[str, Any]


def _matches_filter(metadata: dict[str, Any], metadata_filter: dict[str, Any] | None) -> bool:
    if not metadata_filter:
        return True
    for key, expected in metadata_filter.items():
        value = metadata.get(key)
        if isinstance(expected, dict) and "$in" in expected:
            if value not in expected["$in"]:
                return False
        elif isinstance(expected, (list, tuple, set)):
            if value not in expected:
                return False
        elif value != expected:
            return False
    return True


def _doc_identity(doc: Any) -> tuple:
    meta = doc.metadata or {}
    return (
        doc.page_content,
        meta.get("provenance_id"),
        meta.get("chunk_index"),
        meta.get("page"),
        meta.get("entry_name"),
    )


def format_source_citation(metadata: dict[str, Any]) -> str:
    """Build a concise provenance citation from document metadata."""
    source = metadata.get("source") or "Unknown source"
    title = metadata.get("title") or "Untitled source"
    entry_name = metadata.get("entry_name")
    url = metadata.get("url")
    version = metadata.get("version") or metadata.get("publication")

    if metadata.get("source_type") == "card" or entry_name:
        label = f"CARD — {entry_name or title}"
    else:
        label = str(title)

    parts = [label, str(source)]
    if version:
        parts.append(str(version))
    deduped_parts = list(dict.fromkeys(p for p in parts if p))
    citation = " — ".join(deduped_parts)
    if url:
        citation = f"{citation} ({url})"
    return citation


def _format_context(chunks: list[dict[str, Any]]) -> str:
    blocks = []
    for idx, chunk in enumerate(chunks, start=1):
        citation = format_source_citation(chunk["metadata"])
        blocks.append(f"[{idx}] {citation}\n{chunk['content']}")
    return "\n\n".join(blocks)


def _dedupe_citations(chunks: list[dict[str, Any]]) -> list[str]:
    citations: list[str] = []
    for chunk in chunks:
        citation = format_source_citation(chunk["metadata"])
        if citation not in citations:
            citations.append(citation)
    return citations


@lru_cache(maxsize=4)
def _build_retrievers_and_parser(index_dir: str | None = None) -> _RetrievalBundle:
    """Load and validate the FAISS index, build FAISS + BM25 retrievers."""
    metadata = validate_index(index_dir)

    if settings.EMBEDDING_MODEL != metadata.get("embedding_model"):
        raise RAGIndexUnavailableError(
            f"RAG index embedding model '{metadata.get('embedding_model')}' does not "
            f"match configured EMBEDDING_MODEL '{settings.EMBEDDING_MODEL}'. "
            "Rebuild the index with `python scripts/build_index.py`."
        )

    try:
        from langchain_community.retrievers import BM25Retriever
        from langchain_community.vectorstores import FAISS
        from langchain_huggingface import HuggingFaceEmbeddings
    except ImportError as exc:
        raise RAGIndexUnavailableError(
            f"RAG dependencies are not installed: {exc}"
        ) from exc

    resolved_dir = get_index_dir(index_dir)
    # Public embedding models should not inherit an expired cached HF token.
    model_kwargs = (
        {}
        if os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN")
        else {"token": False}
    )
    embeddings = HuggingFaceEmbeddings(
        model_name=metadata["embedding_model"],
        encode_kwargs={"normalize_embeddings": bool(metadata.get("embedding_normalized", True))},
        model_kwargs=model_kwargs,
    )
    faiss_db = FAISS.load_local(
        str(resolved_dir),
        embeddings,
        allow_dangerous_deserialization=True,
    )
    all_docs = list(faiss_db.docstore._dict.values())
    if not all_docs:
        raise RAGIndexUnavailableError(
            "RAG index docstore is empty; refusing to answer without evidence."
        )

    bm25_retriever = BM25Retriever.from_documents(all_docs)
    bm25_retriever.k = K_BM25

    from langchain_core.output_parsers import PydanticOutputParser

    parser = PydanticOutputParser(pydantic_object=AMRLLMOutput)
    logger.info(
        "[RAG] Loaded index with %d chunks (embedding=%s)",
        len(all_docs),
        metadata["embedding_model"],
    )
    return _RetrievalBundle(
        faiss_db=faiss_db,
        bm25_retriever=bm25_retriever,
        parser=parser,
        metadata=metadata,
    )


@lru_cache(maxsize=1)
def _build_chain():
    """Backward-compatible preload hook: validates and loads the index."""
    _build_retrievers_and_parser()
    logger.info("[RAG] Retrievers and parser pre-loaded successfully.")
    return None


def retrieve_documents(
    query: str,
    *,
    k: int = 4,
    metadata_filter: dict[str, Any] | None = None,
    index_dir: str | None = None,
    min_relevance: float | None = None,
) -> list[dict[str, Any]]:
    """Hybrid dense+sparse retrieval with metadata filtering and relevance gate.

    Returns a list of ``{content, metadata, relevance, score}`` dicts sorted by
    fused reciprocal-rank score. Empty list indicates no sufficiently relevant
    evidence was found.
    """
    if not query or not query.strip():
        return []

    bundle = _build_retrievers_and_parser(index_dir)
    threshold = MIN_RELEVANCE_SCORE if min_relevance is None else min_relevance

    # Dense retrieval (FAISS) — normalized embeddings so L2^2 = 2 - 2*cos.
    candidate_k = max(k * 6, 24)
    dense_raw = bundle.faiss_db.similarity_search_with_score(query, k=candidate_k)
    dense_kept: list[tuple[Any, float]] = []
    for doc, distance in dense_raw:
        if not _matches_filter(doc.metadata or {}, metadata_filter):
            continue
        relevance = max(0.0, min(1.0, 1.0 - float(distance) / 2.0))
        if relevance >= threshold:
            dense_kept.append((doc, relevance))

    # BM25 lexical retrieval with explicit positive score filtering.
    bm25_kept: list[Any] = []
    vectorizer = getattr(bundle.bm25_retriever, "vectorizer", None)
    docs = getattr(bundle.bm25_retriever, "docs", []) or []
    preprocess = getattr(bundle.bm25_retriever, "preprocess_func", lambda q: q.split())
    if vectorizer is not None and hasattr(vectorizer, "get_scores"):
        try:
            scores = vectorizer.get_scores(preprocess(query))
            ranked_indices = sorted(
                (i for i, score in enumerate(scores) if float(score) > 0.0),
                key=lambda i: float(scores[i]),
                reverse=True,
            )
            for idx in ranked_indices:
                if idx >= len(docs):
                    continue
                doc = docs[idx]
                if _matches_filter(doc.metadata or {}, metadata_filter):
                    bm25_kept.append(doc)
                if len(bm25_kept) >= candidate_k:
                    break
        except Exception:
            logger.exception("[RAG] BM25 scoring failed; continuing with dense results")
            bm25_kept = []

    entries: dict[tuple, dict[str, Any]] = {}

    for rank, (doc, relevance) in enumerate(dense_kept, start=1):
        key = _doc_identity(doc)
        entry = entries.setdefault(
            key,
            {
                "content": doc.page_content,
                "metadata": doc.metadata or {},
                "relevance": 0.0,
                "score": 0.0,
            },
        )
        entry["relevance"] = max(entry["relevance"], relevance)
        entry["score"] += FUSION_DENSE_WEIGHT / (_RRF_K + rank)

    for rank, doc in enumerate(bm25_kept, start=1):
        key = _doc_identity(doc)
        entry = entries.setdefault(
            key,
            {
                "content": doc.page_content,
                "metadata": doc.metadata or {},
                "relevance": 0.0,
                "score": 0.0,
            },
        )
        entry["score"] += FUSION_BM25_WEIGHT / (_RRF_K + rank)

    ranked_entries = sorted(
        entries.values(), key=lambda item: item["score"], reverse=True
    )
    for entry in ranked_entries:
        entry["score"] = round(entry["score"], 6)
        entry["relevance"] = round(entry["relevance"], 4)
    return ranked_entries[: max(1, k)]


# ── Prompt ────────────────────────────────────────────────────────────────────
_PROMPT_TEMPLATE = """
You are a clinical microbiologist assistant interpreting an ML antimicrobial
resistance prediction using retrieved reference evidence. Return ONLY valid JSON.

STRICT RULES:
1. Distinguish clearly between: (a) the ML model's resistance prediction,
   (b) retrieved clinical/reference evidence, and (c) your generated explanation.
2. ONLY recommend antibiotics explicitly mentioned in the RETRIEVED EVIDENCE below
   as relevant to this organism/context. Do not use training knowledge for
   patient-specific antibiotic suggestions.
3. Do NOT invent guideline statements, resistance mechanisms, gene names, or sources.
4. If the retrieved evidence is insufficient, set suggestions to
   ["Insufficient data — consult a specialist"] and say so in the explanation.
5. Do NOT present suggestions as definitive treatment instructions; remind the
   clinician to consult a physician and local guidelines.
6. Do NOT repeat raw patient data; explanation must be 2-3 sentences.
7. Never say "I think", "possibly", "may", "might", or "could" — be definitive
   or state insufficient data.

============================================
RETRIEVED EVIDENCE (use ONLY this for clinical claims):
============================================
{context}

============================================
LIVE DATABASE PREDICTION STATISTICS (not clinical guidelines):
============================================
{local_stats}

============================================
PATIENT ML CASE:
============================================
Bacterial species  : {species}
ML resistance profile : {prediction}
Top SHAP features  : {top_features}

============================================
RESPONSE INSTRUCTIONS:
============================================
{format_instructions}

IMPORTANT: Return ONLY the JSON object. No markdown fences or preamble.
"""


def _make_chain(llm, parser):
    from langchain_core.prompts import PromptTemplate

    prompt = PromptTemplate.from_template(_PROMPT_TEMPLATE)
    return prompt | llm | parser


def generate_suggestions(
    species: str,
    prediction: str,
    top_features: dict,
    local_stats: str = "",
    metadata_filter: dict[str, Any] | None = None,
) -> AMROutput:
    """Retrieve evidence, generate grounded suggestions, attach real sources."""
    bundle = _build_retrievers_and_parser()

    display_species = species_display_name(species)
    query = (
        f"Organism: {display_species} | "
        f"Resistance prediction: {prediction} | "
        f"Features: {top_features}"
    )
    chunks = retrieve_documents(query, k=4, metadata_filter=metadata_filter)
    if not chunks:
        return AMROutput(
            explanation=(
                "No sufficiently relevant documents were retrieved from the RAG "
                "knowledge base for this case. The ML prediction is shown for "
                "decision support only; consult a physician and validated local "
                "guidelines before treatment decisions."
            ),
            suggestions=[],
            sources=[],
        )

    sources = _dedupe_citations(chunks)
    payload = {
        "context": _format_context(chunks),
        "local_stats": local_stats or "No local statistics available.",
        "species": display_species,
        "prediction": prediction,
        "top_features": str(top_features),
        "format_instructions": bundle.parser.get_format_instructions(),
    }

    def _call(llm):
        return _make_chain(llm, bundle.parser).invoke(payload)

    result = invoke_with_failover(_call, temperature=0.0, purpose="RAG")
    return AMROutput(
        explanation=result.explanation,
        suggestions=list(result.suggestions or []),
        sources=sources,
    )
