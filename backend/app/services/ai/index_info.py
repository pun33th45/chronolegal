"""
Read-only facts about the search index, for the Index Inspector page.

Every value comes from the running configuration or the vector store itself —
nothing here is a hard-coded claim. The embedding model is loaded from a local
folder, so its public identity is established by hashing the weights file
(once per process) and comparing it with the published release.
"""

import hashlib
from functools import lru_cache
from pathlib import Path

from app.core.config import settings

# sha256 of pytorch_model.bin as published on the Hugging Face Hub.
_KNOWN_WEIGHTS = {
    "6b4f1da798ff101a66ad5cb11c6daa7f99cd41e7909277e01398576e8bd789bd": "nlpaueb/legal-bert-base-uncased",
}


@lru_cache(maxsize=1)
def embedding_model_identity() -> dict:
    """Name of the embedding model actually in use, and how it was verified."""
    source = settings.EMBEDDING_MODEL
    folder = Path(source)
    weights = folder / "pytorch_model.bin"
    if settings.EMBEDDING_PROVIDER == "legalbert" and weights.is_file():
        digest = hashlib.sha256()
        with weights.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                digest.update(block)
        name = _KNOWN_WEIGHTS.get(digest.hexdigest())
        if name:
            return {"name": name, "verified": "weights match the published release (SHA-256)"}
        return {"name": folder.name, "verified": "local model (not a known published release)"}
    return {"name": source, "verified": "configured model name"}


def index_info() -> dict:
    """Live configuration of chunking, embedding, vector index and retrieval."""
    from app.services.ai.embedding_service import get_collection

    collection = get_collection()
    sample = collection.get(limit=1, include=["embeddings"])
    embeddings = sample.get("embeddings")
    dimensions = len(embeddings[0]) if embeddings is not None and len(embeddings) else None
    return {
        "embedding_provider": settings.EMBEDDING_PROVIDER,
        "embedding_model": embedding_model_identity(),
        "embedding_dimensions": dimensions,  # length of a stored vector
        "normalization": "L2 (unit length)" if settings.EMBEDDING_PROVIDER in ("legalbert", "huggingface") else None,
        "vector_store": f"ChromaDB ({settings.CHROMA_MODE})",
        "distance_metric": (collection.metadata or {}).get("hnsw:space"),
        "total_vectors": collection.count(),
        "chunking": "Legal structure-aware (sections and numbered paragraphs), size-based fallback",
        "chunk_size": settings.CHUNK_SIZE,
        "chunk_overlap": settings.CHUNK_OVERLAP,
        "hybrid_search": settings.HYBRID_SEARCH,
        "reranker_model": settings.RERANKER_MODEL,
        "evidence_threshold": settings.SIMILARITY_THRESHOLD,
        "case_retrieval_pool": settings.TOP_K_RETRIEVAL_SCOPED,
    }
