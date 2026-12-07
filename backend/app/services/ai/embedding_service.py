"""
Embedding service — local (HuggingFace) or hosted (OpenAI) provider,
selected via EMBEDDING_PROVIDER. Handles batched encoding, caching, and
ChromaDB insertion.
"""

import asyncio
import hashlib
import time
import threading
import uuid
from functools import lru_cache
from typing import Any

import chromadb
from chromadb.api import ClientAPI
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_core.embeddings import Embeddings
from loguru import logger

from app.core.config import settings
from app.core.redis import cache


class LegalBertEmbeddings(Embeddings):
    """LegalBERT encoder → masked mean pooling → L2-normalized dense vector.

    LegalBERT checkpoints (e.g. law-ai/InLegalBERT) are bare HuggingFace
    encoders, not sentence-transformers-packaged models — they ship no
    ``1_Pooling/config.json``, so LangChain's HuggingFaceEmbeddings (which
    loads models via sentence-transformers) would either fail to load them
    or silently fall back to raw [CLS] pooling. Pooling is done explicitly
    here via the attention mask so padding tokens don't skew the average.
    """

    def __init__(self, model_name: str, device: str = "cpu") -> None:
        import torch
        from transformers import AutoModel, AutoTokenizer

        self._torch = torch
        self._device = device
        logger.info(f"Loading LegalBERT embedding model: {model_name}")
        self._tokenizer = AutoTokenizer.from_pretrained(model_name)
        self._model = AutoModel.from_pretrained(model_name).to(device)
        self._model.eval()

    def _mean_pool(self, texts: list[str]) -> list[list[float]]:
        torch = self._torch
        encoded = self._tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=512,
            return_tensors="pt",
        ).to(self._device)

        with torch.no_grad():
            output = self._model(**encoded)

        token_embeddings = output.last_hidden_state
        mask = (
            encoded["attention_mask"]
            .unsqueeze(-1)
            .expand(token_embeddings.size())
            .float()
        )
        summed = torch.sum(token_embeddings * mask, dim=1)
        counts = torch.clamp(mask.sum(dim=1), min=1e-9)
        pooled = summed / counts
        normalized = torch.nn.functional.normalize(pooled, p=2, dim=1)
        return normalized.cpu().tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        batch_size = settings.EMBEDDING_BATCH_SIZE
        embeddings: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            embeddings.extend(self._mean_pool(texts[i : i + batch_size]))
        return embeddings

    def embed_query(self, text: str) -> list[float]:
        return self._mean_pool([text])[0]


_embedding_model_lock = threading.Lock()


@lru_cache(maxsize=1)
def _get_embedding_model() -> Embeddings:
    # Serialised for the same reason as _get_chroma_client: concurrent first
    # requests would each load the model.
    with _embedding_model_lock:
        return _load_embedding_model()


def _load_embedding_model() -> Embeddings:
    if settings.EMBEDDING_PROVIDER == "openai":
        from langchain_openai import OpenAIEmbeddings

        logger.info(
            f"Loading embedding provider: openai/{settings.OPENAI_EMBEDDING_MODEL}"
        )
        return OpenAIEmbeddings(  # type: ignore[call-arg]
            model=settings.OPENAI_EMBEDDING_MODEL,
            api_key=settings.OPENAI_API_KEY,  # type: ignore[arg-type]
        )

    if settings.EMBEDDING_PROVIDER == "legalbert":
        return LegalBertEmbeddings(
            model_name=settings.EMBEDDING_MODEL,
            device=settings.EMBEDDING_DEVICE,
        )

    logger.info(f"Loading embedding model: {settings.EMBEDDING_MODEL}")
    return HuggingFaceEmbeddings(
        model_name=settings.EMBEDDING_MODEL,
        model_kwargs={"device": settings.EMBEDDING_DEVICE},
        encode_kwargs={
            "normalize_embeddings": True,
            "batch_size": settings.EMBEDDING_BATCH_SIZE,
        },
    )


# lru_cache does not stop two threads that both miss the cache from running
# the body at the same time, and two concurrent PersistentClient starts on one
# directory race: the loser fails with "Could not connect to tenant
# default_tenant" (seen on the first requests after a restart). Starts are
# serialised; a second, sequential start reuses chromadb's per-path system.
_chroma_client_lock = threading.Lock()


@lru_cache(maxsize=1)
def _get_chroma_client() -> ClientAPI:
    with _chroma_client_lock:
        if settings.CHROMA_MODE == "embedded":
            logger.info(
                f"Starting embedded ChromaDB at {settings.CHROMA_PERSIST_DIRECTORY}"
            )
            return chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIRECTORY)

        return chromadb.HttpClient(
            host=settings.CHROMA_HOST,
            port=settings.CHROMA_PORT,
        )


def get_collection() -> chromadb.Collection:
    client = _get_chroma_client()
    return client.get_or_create_collection(
        name=settings.CHROMA_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def query_embedding_cache_key(text: str) -> str:
    """Cache key for a query vector. It names the provider and model, so a
    model change can never return vectors from the previous model; it holds
    nothing user- or scope-specific because the vector depends only on the
    text (filters are applied to the search, not to the embedding)."""
    model = settings.OPENAI_EMBEDDING_MODEL if settings.EMBEDDING_PROVIDER == "openai" else settings.EMBEDDING_MODEL
    ident = hashlib.md5(f"{settings.EMBEDDING_PROVIDER}|{model}".encode()).hexdigest()[:12]
    return f"embed:{ident}:{hashlib.md5(text.encode()).hexdigest()}"


class EmbeddingService:
    def __init__(self) -> None:
        self._model: Embeddings | None = None
        self._collection: chromadb.Collection | None = None
        # The retrieval benchmark turns the query-vector cache off so every
        # timed query (in every trial) pays for its embedding, and passes a
        # dict here to receive per-stage timings. Production leaves both alone.
        self.query_cache = True
        self.stage_timings: dict[str, float] | None = None

    def _note(self, stage: str, since: float) -> None:
        if self.stage_timings is not None:
            ms = (time.perf_counter() - since) * 1000
            self.stage_timings[stage] = round(self.stage_timings.get(stage, 0.0) + ms, 2)

    @property
    def model(self) -> Embeddings:
        if self._model is None:
            self._model = _get_embedding_model()
        return self._model

    @property
    def collection(self) -> chromadb.Collection:
        if self._collection is None:
            self._collection = get_collection()
        return self._collection

    async def embed_text(self, text: str) -> list[float]:
        cache_key = query_embedding_cache_key(text)
        if self.query_cache:
            cached = await cache.get(cache_key)
            if cached:
                return cached

        loop = asyncio.get_event_loop()
        t0 = time.perf_counter()
        embedding = await loop.run_in_executor(None, self.model.embed_query, text)
        self._note("embed_ms", t0)
        if self.query_cache:
            await cache.set(cache_key, embedding, ttl=86400)
        return embedding

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        loop = asyncio.get_event_loop()
        embeddings = await loop.run_in_executor(None, self.model.embed_documents, texts)
        return embeddings

    async def upsert_chunks(
        self,
        chunks: list[str],
        metadatas: list[dict[str, Any]],
        ids: list[str],
    ) -> None:
        if not chunks:
            return

        batch_size = settings.EMBEDDINGS_BATCH_SIZE
        for i in range(0, len(chunks), batch_size):
            batch_texts = chunks[i : i + batch_size]
            batch_meta = metadatas[i : i + batch_size]
            batch_ids = ids[i : i + batch_size]

            embeddings = await self.embed_texts(batch_texts)

            loop = asyncio.get_event_loop()
            # ChromaDB's Collection.upsert stub types embeddings/metadatas
            # as narrow Unions that plain list[list[float]]/list[dict] fail
            # to satisfy only because List is invariant — this is exactly
            # ChromaDB's own documented usage pattern.
            await loop.run_in_executor(
                None,
                lambda: self.collection.upsert(
                    documents=batch_texts,
                    embeddings=embeddings,  # type: ignore[arg-type]
                    metadatas=batch_meta,  # type: ignore[arg-type]
                    ids=batch_ids,
                ),
            )
            logger.debug(
                f"Upserted batch {i // batch_size + 1}: {len(batch_texts)} chunks"
            )

    async def similarity_search(
        self,
        query: str,
        n_results: int = 20,
        where: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        query_embedding = await self.embed_text(query)

        loop = asyncio.get_event_loop()

        def _query():
            kwargs = {
                "query_embeddings": [query_embedding],
                "n_results": n_results,
                "include": ["documents", "metadatas", "distances"],
            }
            if where:
                kwargs["where"] = where
            return self.collection.query(**kwargs)

        t0 = time.perf_counter()
        results = await loop.run_in_executor(None, _query)
        self._note("vector_search_ms", t0)
        return results

    async def get_collection_count(self) -> int:
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.collection.count)

    async def trigger_full_reindex(self) -> str:
        task_id = str(uuid.uuid4())
        asyncio.create_task(self._reindex_all(task_id))
        return task_id

    async def _reindex_all(self, task_id: str) -> None:
        logger.info(f"Full reindex started: task_id={task_id}")
        await cache.set(f"reindex:{task_id}", {"status": "running", "progress": 0})
        try:
            from app.core.database import AsyncSessionLocal
            from app.services.legal.case_service import CaseService

            async with AsyncSessionLocal() as db:
                case_svc = CaseService(db)
                cases = await case_svc.get_unembedded(limit=10000)
                total = len(cases)
                failed = 0
                for i, case in enumerate(cases):
                    try:
                        chunk_count = await self._embed_case(case)
                        case.is_embedded = True
                        case.chunk_count = chunk_count
                        await db.commit()
                    except Exception as exc:
                        failed += 1
                        logger.warning(f"Reindex: case {case.case_id} failed: {exc}")
                        await db.rollback()
                    progress = int((i + 1) / total * 100)
                    await cache.set(
                        f"reindex:{task_id}",
                        {"status": "running", "progress": progress, "failed": failed},
                        ttl=3600,
                    )
            await cache.set(
                f"reindex:{task_id}",
                {"status": "done", "progress": 100, "failed": failed},
                ttl=3600,
            )
            logger.info(f"Full reindex completed: task_id={task_id}, failed={failed}")
        except Exception as e:
            logger.error(f"Reindex failed: {e}")
            await cache.set(
                f"reindex:{task_id}", {"status": "failed", "error": str(e)}, ttl=3600
            )

    async def _embed_case(self, case: Any) -> int:
        from app.services.ai.chunker import TextChunker

        chunker = TextChunker()
        chunks = chunker.chunk(case.full_text or "")
        if not chunks:
            return 0

        ids = [f"{case.case_id}__chunk_{i}" for i in range(len(chunks))]
        metadatas = [
            {
                "case_id": case.case_id,
                "case_name": case.case_name,
                "court": case.court or "",
                "date": str(case.judgment_date) if case.judgment_date else "",
                "chunk_index": i,
            }
            for i in range(len(chunks))
        ]
        await self.upsert_chunks(chunks, metadatas, ids)
        return len(chunks)
