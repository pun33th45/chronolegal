"""
Remaining-time estimate for judgment uploads, based on the real pipeline.

Each stage is modelled as ``seconds ≈ fixed + rate × size`` where size is the
quantity that actually drives that stage's cost:

    extracting           file megabytes (per file type)
    chunking             extracted characters
    extracting_entities  1 (one Groq call on the first 8,000 characters)
    embedding            chunks (LegalBERT on CPU)
    indexing             chunks (Chroma upsert + Postgres inserts/commit)

Each model is a least-squares fit over the most recent successful uploads.
Until real uploads have been seen, the fits use bootstrap samples measured
on this machine (see _BOOTSTRAP). Everything is in-process: no per-chunk
writes, no extra model or LLM calls.
"""

import time
from collections import deque
from dataclasses import dataclass, field

STAGES = ("extracting", "chunking", "extracting_entities", "embedding", "indexing")

# Measured on the deployment machine (CPU LegalBERT, Groq NER, Supabase
# Postgres, embedded Chroma) from ten real-judgment uploads, 3 to 1,122
# chunks, TXT/DOCX/PDF: six on battery power (CPU throttled, ~0.15 s per
# chunk to embed) and four on mains power (~0.11 s/chunk), so the starting
# model sits between the two and the live embedding rate corrects it.
# (size, seconds) pairs per stage; aged out of the rolling window as real
# uploads are recorded.
_BOOTSTRAP: dict[str, list[tuple[float, float]]] = {
    "extracting:pdf": [(0.072108, 0.23), (0.002081, 0.0), (0.478045, 0.45)],
    "extracting:docx": [(0.081376, 0.41), (0.072261, 0.45)],
    "extracting:txt": [(0.003472, 0.0), (0.06394, 0.0), (0.170485, 0.0), (0.002573, 0.0), (0.127439, 0.0)],
    "chunking": [(3472, 0.0), (63940, 0.0), (125490, 0.01), (61591, 0.01), (1419, 0.0), (170483, 0.02),
                 (2573, 0.0), (104323, 0.01), (409007, 0.02), (127439, 0.01)],
    "extracting_entities": [(1, 2.64), (1, 5.68), (1, 0.92), (1, 1.08), (1, 0.97), (1, 1.01),
                            (1, 1.54), (1, 5.74), (1, 1.09), (1, 0.88)],
    "embedding": [(10, 2.11), (176, 28.06), (348, 53.26), (167, 27.47), (3, 0.72), (471, 72.0),
                  (9, 0.62), (289, 29.34), (1122, 120.4), (346, 37.85)],
    "indexing": [(10, 7.08), (176, 4.69), (348, 8.87), (167, 3.70), (3, 1.99), (471, 6.86),
                 (9, 6.35), (289, 4.47), (1122, 7.49), (346, 2.37)],
}
# Text characters per file byte, and characters per chunk — used only for
# the pre-upload estimate, before the real text/chunk count is known.
_BOOTSTRAP_CHARS_PER_BYTE: dict[str, float] = {"pdf": 0.856, "docx": 1.49, "txt": 1.0}
_BOOTSTRAP_CHARS_PER_CHUNK = 362.0

_WINDOW = 20  # recent successful uploads kept per stage


def file_kind(filename: str, content_type: str = "") -> str:
    name = filename.lower()
    if content_type == "application/pdf" or name.endswith(".pdf"):
        return "pdf"
    if name.endswith((".doc", ".docx")) or "word" in content_type:
        return "docx"
    return "txt"


class _LinearCost:
    """seconds = fixed + rate * size, fitted over recent (size, seconds)."""

    def __init__(self, bootstrap: list[tuple[float, float]]) -> None:
        self.samples: deque[tuple[float, float]] = deque(bootstrap, maxlen=_WINDOW)
        self.real_samples = 0

    def add(self, size: float, seconds: float) -> None:
        self.samples.append((size, seconds))
        self.real_samples += 1

    def predict(self, size: float) -> float | None:
        pts = list(self.samples)
        if not pts:
            return None
        n = len(pts)
        mx = sum(x for x, _ in pts) / n
        my = sum(y for _, y in pts) / n
        var = sum((x - mx) ** 2 for x, _ in pts)
        if var < 1e-12:
            # One distinct size seen: scale proportionally if it's a size
            # driven stage, otherwise treat it as a constant cost.
            rate = my / mx if mx > 0 else 0.0
            return max(0.0, rate * size) if mx > 0 else max(0.0, my)
        rate = max(0.0, sum((x - mx) * (y - my) for x, y in pts) / var)
        fixed = max(0.0, my - rate * mx)
        return fixed + rate * size


class _Ratio:
    """Rolling mean of a ratio (e.g. characters per chunk)."""

    def __init__(self, bootstrap: float) -> None:
        self.values: deque[float] = deque([bootstrap], maxlen=_WINDOW)

    def add(self, value: float) -> None:
        self.values.append(value)

    @property
    def value(self) -> float:
        return sum(self.values) / len(self.values)


@dataclass
class UploadRun:
    """Timing state for one in-flight upload (in-memory only)."""

    kind: str
    file_bytes: int
    started: float = field(default_factory=time.perf_counter)
    stage: str = "queued"
    stage_started: float = field(default_factory=time.perf_counter)
    durations: dict[str, float] = field(default_factory=dict)
    text_chars: int | None = None
    chunks: int | None = None
    embedded: int = 0
    # The first LegalBERT batch includes model warm-up (measured ~1.6x a
    # normal batch), so live throughput is measured from the end of it.
    first_batch_at: float | None = None
    first_batch_n: int = 0
    last_batch_at: float | None = None

    def set_embedded(self, n: int) -> None:
        now = time.perf_counter()
        if self.first_batch_at is None and n > 0:
            self.first_batch_at, self.first_batch_n = now, n
        self.embedded, self.last_batch_at = n, now

    def enter(self, stage: str) -> None:
        now = time.perf_counter()
        if self.stage in STAGES:
            self.durations[self.stage] = now - self.stage_started
        self.stage, self.stage_started = stage, now

    def finish(self) -> None:
        self.enter("done")


class UploadEstimator:
    def __init__(self) -> None:
        self.models = {key: _LinearCost(pts) for key, pts in _BOOTSTRAP.items()}
        self.chars_per_byte = {k: _Ratio(v) for k, v in _BOOTSTRAP_CHARS_PER_BYTE.items()}
        self.chars_per_chunk = _Ratio(_BOOTSTRAP_CHARS_PER_CHUNK)

    # ── calibration ──────────────────────────────────────────────────────
    def record(self, run: UploadRun) -> None:
        """Learn from a successfully completed upload."""
        d, mb = run.durations, run.file_bytes / 1_000_000
        if "extracting" in d:
            self.models[f"extracting:{run.kind}"].add(mb, d["extracting"])
        if "chunking" in d and run.text_chars:
            self.models["chunking"].add(run.text_chars, d["chunking"])
        if "extracting_entities" in d:
            self.models["extracting_entities"].add(1, d["extracting_entities"])
        if run.chunks:
            if "embedding" in d:
                self.models["embedding"].add(run.chunks, d["embedding"])
            if "indexing" in d:
                self.models["indexing"].add(run.chunks, d["indexing"])
        if run.text_chars and run.file_bytes:
            self.chars_per_byte[run.kind].add(run.text_chars / run.file_bytes)
        if run.text_chars and run.chunks:
            self.chars_per_chunk.add(run.text_chars / run.chunks)

    @property
    def calibrated(self) -> bool:
        """True once real uploads (not just bootstrap data) back the model."""
        return self.models["embedding"].real_samples > 0

    # ── prediction ───────────────────────────────────────────────────────
    def _stage_seconds(self, stage: str, kind: str, mb: float, chars: float, chunks: float) -> float:
        key = f"extracting:{kind}" if stage == "extracting" else stage
        size = {"extracting": mb, "chunking": chars, "extracting_entities": 1}.get(stage, chunks)
        return self.models[key].predict(size) or 0.0

    def initial_estimate(self, file_bytes: int, kind: str) -> tuple[int, str]:
        """Before processing: only the file's size and type are known."""
        chars = file_bytes * self.chars_per_byte[kind].value
        chunks = chars / self.chars_per_chunk.value
        total = sum(self._stage_seconds(s, kind, file_bytes / 1_000_000, chars, chunks) for s in STAGES)
        return round(total), "low"

    def remaining(self, run: UploadRun, batch: int) -> tuple[int | None, str]:
        """Remaining seconds for an in-flight upload, from its real progress."""
        now = time.perf_counter()
        mb = run.file_bytes / 1_000_000
        chars = run.text_chars if run.text_chars is not None else run.file_bytes * self.chars_per_byte[run.kind].value
        chunks = run.chunks if run.chunks is not None else chars / self.chars_per_chunk.value
        if run.stage not in STAGES and run.stage != "queued":
            return None, "high"

        current_idx = STAGES.index(run.stage) if run.stage in STAGES else -1
        total = 0.0
        confidence = "medium" if run.chunks is not None else "low"
        for i, stage in enumerate(STAGES):
            if i < current_idx:
                continue
            predicted = self._stage_seconds(stage, run.kind, mb, chars, chunks)
            if i > current_idx:
                total += predicted
                continue
            elapsed = now - run.stage_started
            done_after_first = run.embedded - run.first_batch_n
            if stage == "embedding" and run.chunks and run.first_batch_at is not None and done_after_first > 0:
                # Live throughput of THIS run (after the warm-up batch),
                # measured at the last completed batch — measuring up to
                # "now" would make the estimate climb between batches.
                # Time already spent on the in-progress batch is deducted.
                last = run.last_batch_at or now
                rate_s = (last - run.first_batch_at) / done_after_first
                live = max((run.chunks - run.embedded) * rate_s - (now - last), 0.0)
                modelled = max(predicted - elapsed, 0.0)
                weight = min(1.0, done_after_first / (2 * batch))
                total += weight * live + (1 - weight) * modelled
                if weight >= 0.5:
                    confidence = "high"
            else:
                total += max(predicted - elapsed, 0.0)
                if stage == "indexing":
                    confidence = "high"
        if not self.calibrated and confidence == "high":
            confidence = "medium"
        return max(0, round(total)), confidence


upload_estimator = UploadEstimator()
