"""
Handles uploaded PDF/DOCX/TXT documents, extracts text, chunks, and embeds.
"""

import asyncio
import bisect
import hashlib
import re
import uuid
from pathlib import Path

from loguru import logger

from app.core.config import settings
from app.schemas.case import UNKNOWN_COURT
from app.services.ai.chunker import LegalChunker
from app.services.ai.embedding_service import EmbeddingService
from app.services.ai.case_metadata import apply_case_metadata, extract_case_metadata, normalize_case_name, summarize_case
from app.services.ai.llm_provider import generate_text
from app.services.ai.judgment_date import extract_judgment_date
from app.services.ai.ner_service import NERService
from app.services.ai.upload_estimator import UploadRun, file_kind, upload_estimator

# The event loop only holds a *weak* reference to tasks created via
# asyncio.create_task — an unreferenced task can be garbage-collected
# mid-execution, silently abandoning upload processing. Keeping a strong
# reference here (and discarding it once done) prevents that.
_background_tasks: set[asyncio.Task] = set()

# Upload task status is tracked in-process rather than via the Redis-backed
# `cache` used elsewhere: every other use of `cache` treats a miss as "not
# cached, recompute" (a real but harmless degradation when Redis is down —
# e.g. this app's default REDIS_URL points at the `redis` Docker Compose
# hostname, which doesn't resolve when running bare uvicorn locally). Upload
# status has no such fallback — it *is* the data, not a cache of it — so a
# Redis outage would otherwise make every "processing your document" poll
# return 404 forever. A single local uvicorn process is exactly this app's
# deployment model, so a plain dict is a correct store here, not a shortcut.
_upload_status: dict[str, dict] = {}
# Per-task stage timing for the remaining-time estimate (in-memory only;
# removed once the task finishes).
_upload_runs: dict[str, UploadRun] = {}
# SHA-256 of each upload's bytes, to refuse an identical upload while one is
# still being processed (in-memory, like the status above).
_upload_sha: dict[str, str] = {}

# Below chromadb's max upsert batch size (5,461 in chromadb 1.5).
_UPSERT_BATCH = 5000


class _UserFacingError(Exception):
    """An upload failure whose message is safe and useful to show the user."""


class DocumentProcessor:
    async def process_upload(
        self,
        content: bytes,
        filename: str,
        content_type: str,
        user_id: str,
    ) -> str:
        task_id = str(uuid.uuid4())
        _upload_runs[task_id] = UploadRun(kind=file_kind(filename, content_type), file_bytes=len(content))
        _upload_status[task_id] = {
            "status": "queued",
            "filename": filename,
            "user_id": user_id,
        }
        _upload_sha[task_id] = hashlib.sha256(content).hexdigest()
        task = asyncio.create_task(
            self._process(task_id, content, filename, content_type, user_id)
        )
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)
        return task_id

    @staticmethod
    def in_flight_task_for(content: bytes, user_id: str) -> str | None:
        """Task id of this user's upload of exactly these bytes that is still
        being processed (a double-click, a retried request, a second tab).
        Other users' uploads are never matched: that would reveal what they
        are uploading."""
        digest = hashlib.sha256(content).hexdigest()
        for task_id, sha in list(_upload_sha.items()):
            status = _upload_status.get(task_id, {})
            state = status.get("status")
            if sha == digest and state not in (None, "done", "failed") and status.get("user_id") == str(user_id):
                return task_id
        return None

    @staticmethod
    async def find_case_with_text(text: str, user_id: str) -> tuple[str, str] | None:
        """(case_id, case_name) of a judgment this user can read that is
        already stored with exactly this text. Compared by md5 in the
        database, so it also covers judgments uploaded before this check
        existed (no new column needed). Judgments the user cannot read are
        not considered: naming one would reveal another user's private
        upload, and the user may add their own copy."""
        from sqlalchemy import text as sql

        from app.core.database import AsyncSessionLocal
        from app.services.legal.access import VISIBLE_SQL, visible_params

        digest = hashlib.md5(text.encode("utf-8")).hexdigest()
        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    sql(
                        "SELECT case_id, case_name FROM legal_cases "
                        "WHERE full_text IS NOT NULL AND md5(full_text) = :h AND "
                        + VISIBLE_SQL + " LIMIT 1"
                    ),
                    {"h": digest, **visible_params(user_id)},
                )
            ).first()
        return (row[0], row[1]) if row else None

    async def get_task_status(self, task_id: str, user_id: str) -> dict | None:
        """Returns None if the task doesn't exist or belongs to another user."""
        status = _upload_status.get(task_id)
        if status is None or status.get("user_id") != user_id:
            return None
        run = _upload_runs.get(task_id)
        if run is None:
            return status
        # Computed at read time from the run's real progress, so the estimate
        # reflects how long each stage has actually been running.
        seconds, confidence = upload_estimator.remaining(run, settings.EMBEDDING_BATCH_SIZE)
        return {
            **status,
            "embedded_chunks": run.embedded,
            "estimated_seconds_remaining": seconds,
            "estimate_confidence": confidence,
        }

    @staticmethod
    def initial_estimate(file_bytes: int, filename: str) -> dict:
        seconds, confidence = upload_estimator.initial_estimate(file_bytes, file_kind(filename))
        return {"estimated_seconds": seconds, "estimate_confidence": confidence}

    async def _process(
        self,
        task_id: str,
        content: bytes,
        filename: str,
        content_type: str,
        user_id: str,
    ) -> None:
        # Every status update below must carry user_id/filename forward —
        # each write replaces the whole stored value, so omitting them
        # would silently break get_task_status's ownership check the
        # moment processing moves past "queued".
        base = {"user_id": user_id, "filename": filename}
        run = _upload_runs[task_id]
        doc_id: str | None = None
        vectors_written = False
        committed = False
        try:
            run.enter("extracting")
            _upload_status[task_id] = {**base, "status": "extracting"}
            text, page_starts = await self._extract_text(content, content_type, filename)
            run.text_chars = len(text)
            if not text.strip():
                raise _UserFacingError(
                    "We couldn't find any readable text in this file. If it is a "
                    "scanned PDF, upload a text-based PDF, DOCX or TXT instead."
                )

            # Before any expensive work: the same judgment text is already stored.
            existing = await self.find_case_with_text(text, user_id)
            if existing is not None:
                raise _UserFacingError(
                    f"This judgment is already in the knowledge base as “{existing[1]}”, "
                    "so it was not added again."
                )

            doc_id = f"upload_{user_id}_{task_id[:8]}"
            case_name = normalize_case_name(self._detect_case_title(text) or filename.rsplit(".", 1)[0])

            run.enter("chunking")
            _upload_status[task_id] = {**base, "status": "chunking"}
            chunker = LegalChunker()
            chunks = chunker.chunk_legal(
                text, {"case_id": doc_id, "case_name": case_name}
            )

            if page_starts:
                self._assign_pages(chunks, text, page_starts)

            run.chunks = len(chunks)
            run.enter("extracting_entities")
            _upload_status[task_id] = {
                **base,
                "status": "extracting_entities",
                "chunks": len(chunks),
            }
            ner_service = NERService()
            entities = await ner_service.extract(text)
            # NERService.extract() already retries internally if the LLM
            # returns a genuinely blank response (the actual transient-hiccup
            # case this used to guard against) — a second outer retry here
            # just doubled worst-case NER latency (up to 4 sequential Groq
            # calls) without meaningfully improving accuracy, since a fully
            # empty *parsed* result after that internal retry usually means
            # the judgment really has nothing extractable, not a fluke.
            court = entities.courts[0] if entities.courts else UNKNOWN_COURT
            # The decision date as stated by the court (header, "Decided on",
            # signature block), falling back to the first date NER found.
            found_date = extract_judgment_date(text, entities.dates)
            judgment_date = found_date.value if found_date else None
            # Bench, statutes, provisions, articles, directions and outcome are
            # read from the FULL text (NER only sees the first 8,000 chars).
            case_meta = extract_case_metadata(text, entities.judges)
            core_issue, outcome = await summarize_case(text, case_meta, generate_text)
            raw_date = found_date.raw if found_date else (entities.dates[0] if entities.dates else None)
            # ISO YYYY-MM-DD when known: citations, the Search page and the
            # browser's Date parser all read it (raw forms like "26th August
            # 1986" or day-first "18/12/1996" don't parse). Same as
            # scripts/backfill_chunk_dates.py.
            chunk_date = judgment_date.isoformat() if judgment_date else (raw_date or "")
            for _, meta in chunks:
                meta["court"] = court
                meta["date"] = chunk_date

            run.enter("embedding")
            _upload_status[task_id] = {
                **base,
                "status": "embedding",
                "chunks": len(chunks),
            }

            ids = [f"{doc_id}__chunk_{i}" for i in range(len(chunks))]
            texts = [c[0] for c in chunks]
            metadatas = [
                {k: v for k, v in meta.items() if v is not None} for _, meta in chunks
            ]

            embedder = EmbeddingService()
            # Fed in the model's own batch size, so the work done is the
            # same as one call, while progress can be reported per batch.
            embeddings: list[list[float]] = []
            step = settings.EMBEDDING_BATCH_SIZE
            for i in range(0, len(texts), step):
                embeddings.extend(await embedder.embed_texts(texts[i : i + step]))
                run.set_embedded(len(embeddings))

            run.enter("indexing")
            _upload_status[task_id] = {
                **base,
                "status": "indexing",
                "chunks": len(chunks),
            }
            # Chroma rejects a single upsert larger than its max batch size
            # (5,461 records in chromadb 1.5), which a long judgment such as
            # the full Kesavananda Bharati PDF (~6,400 chunks) exceeds —
            # write in fixed-size slices instead.
            loop = asyncio.get_event_loop()
            vectors_written = True  # from here on, a failure must remove them
            for i in range(0, len(ids), _UPSERT_BATCH):
                batch = slice(i, i + _UPSERT_BATCH)
                await loop.run_in_executor(
                    None,
                    lambda b=batch: embedder.collection.upsert(
                        documents=texts[b],
                        embeddings=embeddings[b],  # type: ignore[arg-type]
                        metadatas=metadatas[b],  # type: ignore[arg-type]
                        ids=ids[b],
                    ),
                )

            from app.core.database import AsyncSessionLocal
            from app.services.legal.case_service import CaseService

            async with AsyncSessionLocal() as db:
                case_svc = CaseService(db)
                case = await case_svc.create_case(
                    case_id=doc_id,
                    case_name=case_name,
                    full_text=text,
                    court=court,
                    source_file=filename,
                )
                case.parties = entities.parties or None
                case.judgment_date = judgment_date
                case.date_raw = raw_date
                # Provenance: a user-supplied copy, not a verified official report.
                extra = {
                    "provenance": "user_upload",
                    "uploaded_by": user_id,
                    "verified": False,
                    "file_sha256": _upload_sha.get(task_id),
                }
                if found_date:
                    extra["judgment_date_source"] = found_date.source
                case.extra_metadata = extra
                apply_case_metadata(case, case_meta, core_issue, outcome)
                case.is_embedded = True
                case.chunk_count = len(chunks)
                await case_svc.add_chunks(case.id, chunks, ids)
                await db.commit()
                committed = True

            # Keep the original file so "View Source" can open it with the
            # cited passage highlighted. Best effort: research works without it.
            try:
                await loop.run_in_executor(None, lambda: self._save_original(doc_id, filename, content))
            except OSError as e:
                logger.warning(f"Could not store original file for {doc_id}: {e}")

            # Legal events + temporal knowledge graph from the same passages
            # (rule-based, ~0.1-0.7 s). Best effort: it is rebuilt on first
            # use if this fails, and never fails the upload.
            try:
                from app.services.temporal import store as temporal_store

                graph = await temporal_store.get_or_build(doc_id, chunks=list(chunks), force=True)
                if graph:
                    logger.info(f"Temporal graph built for {doc_id}: {graph['stats']}")
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Temporal graph extraction failed for {doc_id}: {e}")

            run.finish()
            upload_estimator.record(run)
            _upload_runs.pop(task_id, None)
            _upload_status[task_id] = {
                **base,
                "status": "done",
                "doc_id": doc_id,
                "case_id": doc_id,
                "chunk_count": len(chunks),
            }
            logger.info(
                f"Document processed: task_id={task_id}, chunks={len(chunks)}, "
                f"kind={run.kind}, bytes={run.file_bytes}, chars={run.text_chars}, "
                "stage_seconds="
                + ", ".join(f"{k}={v:.2f}" for k, v in run.durations.items())
            )

        except Exception as e:
            logger.error(f"Document processing failed: task_id={task_id}, error={e}")
            if vectors_written and not committed and doc_id:
                # No database record exists for these vectors: remove them so
                # search and chat can never retrieve an orphaned judgment.
                try:
                    collection = EmbeddingService().collection
                    await asyncio.get_event_loop().run_in_executor(
                        None, lambda: collection.delete(where={"case_id": doc_id})
                    )
                    logger.info(f"Removed vectors of failed upload {doc_id}")
                except Exception as cleanup_error:
                    logger.error(f"Could not remove vectors of failed upload {doc_id}: {cleanup_error}")
            # The browser gets a plain-language reason, never the internal
            # exception text (stack details, library errors, file paths).
            message = (
                str(e)
                if isinstance(e, _UserFacingError)
                else "Something went wrong while processing this judgment. Please try again."
            )
            failed_stage = _upload_status.get(task_id, {}).get("status")
            _upload_runs.pop(task_id, None)
            _upload_status[task_id] = {
                **base,
                "status": "failed",
                "error": message,
                "failed_stage": failed_stage,
            }

    _CASE_TITLE_RE = re.compile(
        r"^.{1,150}?\b(?:v\.?|vs\.?|versus)\b.{1,150}$", re.IGNORECASE
    )

    # Official Supreme Court (JUDIS) judgments put the parties on separate
    # lines: "PETITIONER: <names> Vs. RESPONDENT: <names> DATE OF JUDGMENT:".
    _JUDIS_PARTIES_RE = re.compile(
        r"PETITIONER:\s*(.+?)\s+V(?:s|ersus)?\.?\s+RESPONDENT:\s*(.+?)\s+DATE OF JUDGMENT",
        re.IGNORECASE,
    )
    _HONORIFIC_RE = re.compile(r"^(?:SHRI|SRI|SMT\.?|KUMARI|KUM\.?|DR\.?|M/S\.?|THE)\s+", re.IGNORECASE)
    _LOWER_WORDS = {"of", "and", "the", "for", "in", "on", "at", "to", "by"}

    @classmethod
    def _party_name(cls, raw: str) -> str:
        """Lead party in conventional case-title form: 'SHRI D.K. BASU,ASHOK
        K. JOHRI' -> 'D.K. Basu'; 'STATE OF WEST BENGAL' -> 'State of West Bengal'."""
        lead = cls._HONORIFIC_RE.sub("", raw.split(",")[0].strip()).strip()
        words = []
        for i, w in enumerate(lead.split()):
            if "." in w.rstrip(".") or (len(w) <= 2 and w.endswith(".")):
                words.append(w.upper())  # initials / abbreviations: D.K., U.P.
            elif i > 0 and w.lower() in cls._LOWER_WORDS:
                words.append(w.lower())
            else:
                words.append(w[:1].upper() + w[1:].lower())
        return " ".join(words)

    @classmethod
    def _detect_case_title(cls, text: str) -> str | None:
        """Indian judgments conventionally open with the case title in
        "X v. Y" / "X vs. Y" / "X versus Y" form (every seeded demo case
        follows this same convention) — checking the first few non-empty
        lines for that pattern gives a real case name instead of falling
        back to the uploaded filename, which is what the query rewriter
        and Case Viewer otherwise display verbatim. Official JUDIS PDFs
        split the parties across lines, so that header is recognised first."""
        judis = cls._JUDIS_PARTIES_RE.search(" ".join(text[:3000].split()))
        if judis:
            petitioner, respondent = (cls._party_name(g) for g in judis.groups())
            if petitioner and respondent:
                return f"{petitioner} v. {respondent}"
        for line in text.strip().splitlines()[:5]:
            line = line.strip()
            if line and cls._CASE_TITLE_RE.match(line):
                return line
        return None

    async def _extract_text(
        self, content: bytes, content_type: str, filename: str
    ) -> tuple[str, list[int] | None]:
        """Returns (text, start offset of each PDF page within that text —
        None for non-PDF files)."""
        loop = asyncio.get_event_loop()

        if content_type == "application/pdf" or filename.endswith(".pdf"):
            return await loop.run_in_executor(None, self._extract_pdf, content)
        if content_type in (
            "application/msword",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ) or filename.endswith((".doc", ".docx")):
            return await loop.run_in_executor(None, self._extract_docx, content), None
        return content.decode("utf-8", errors="replace"), None

    def _extract_pdf(self, content: bytes) -> tuple[str, list[int]]:
        import io

        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        pages = [page.extract_text() or "" for page in reader.pages]
        starts, offset = [], 0
        for page_text in pages:
            starts.append(offset)
            offset += len(page_text) + 1  # the "\n" joining pages
        return "\n".join(pages), starts

    @staticmethod
    def _assign_pages(chunks: list[tuple[str, dict]], text: str, page_starts: list[int]) -> None:
        """Sets each passage's 1-based PDF page (where it starts), so
        citations can say "Page 4"."""
        for chunk_text, meta in chunks:
            start = meta.get("start_char", -1)
            if start is None or start < 0:
                start = max(text.find(chunk_text[:80]), 0)
            meta["page_number"] = bisect.bisect_right(page_starts, start)

    @staticmethod
    def original_path(case_id: str) -> Path | None:
        """Stored original file of an uploaded judgment, if there is one."""
        folder = Path(settings.UPLOAD_DIR)
        matches = sorted(folder.glob(f"{case_id}.*")) if folder.is_dir() else []
        return matches[0] if matches else None

    @staticmethod
    def _save_original(case_id: str, filename: str, content: bytes) -> None:
        folder = Path(settings.UPLOAD_DIR)
        folder.mkdir(parents=True, exist_ok=True)
        ext = Path(filename).suffix.lower()
        (folder / f"{case_id}{ext if ext in ('.pdf', '.docx', '.txt') else '.bin'}").write_bytes(content)

    def _extract_docx(self, content: bytes) -> str:
        import io

        from docx import Document

        doc = Document(io.BytesIO(content))
        return "\n".join(para.text for para in doc.paragraphs)
