"""Startup warm-up of the NLI claim verifier.

Startup (app.main.lifespan) waits for _warmup_models() before uvicorn binds
its port. The NLI model was not baked into the image, so a container started
without it downloaded ~550MB from Hugging Face there; a stalled download left
the container in "health: starting" with nothing logged after "LLM client
built". These tests pin the fix: the model is baked into the image, and the
warm-up logs before and after loading it."""

import re
from pathlib import Path

import pytest
from loguru import logger

from app.core.config import settings

_DOCKERFILE = Path(__file__).resolve().parents[2] / "Dockerfile"


def _production_stage() -> str:
    text = _DOCKERFILE.read_text(encoding="utf-8")
    return text[text.index("AS production"):]


def test_default_nli_model_is_baked_into_the_production_image():
    stage = _production_stage()
    arg = re.search(r"^ARG NLI_MODEL=(\S+)$", stage, re.M)
    assert arg, "production stage must declare ARG NLI_MODEL"
    assert arg.group(1) == settings.model_fields["VERIFIER_NLI_MODEL"].default
    assert "CrossEncoder('${NLI_MODEL}')" in stage


@pytest.fixture
def _no_other_models(monkeypatch):
    from app.services.ai import embedding_service, llm_provider, reranker

    def boom():
        raise RuntimeError("no models in unit tests")

    monkeypatch.setattr(embedding_service, "_get_embedding_model", boom)
    monkeypatch.setattr(reranker, "_get_cross_encoder", boom)
    monkeypatch.setattr(llm_provider, "get_llm", lambda: None)
    monkeypatch.setattr(settings, "HYBRID_SEARCH", False)
    monkeypatch.setattr(settings, "CLAIM_VERIFICATION_ENABLED", True)
    monkeypatch.setattr(settings, "VERIFIER_USE_NLI", True)


@pytest.fixture
def logs():
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(m.record["level"].name + " " + m.record["message"]), level="INFO")
    yield lines
    logger.remove(sink)


async def test_nli_warmup_logs_before_and_after_loading(monkeypatch, _no_other_models, logs):
    from app import main
    from app.services.verification import nli

    scored = []

    class FakeNLI:
        def score(self, pairs):
            scored.append(pairs)
            return []

    monkeypatch.setattr(nli, "get_nli", lambda: FakeNLI())
    await main._warmup_models()

    assert scored == [[("warm up", "warm up")]]
    start = next(i for i, m in enumerate(logs) if m.startswith("INFO Loading NLI claim verifier:"))
    done = next(i for i, m in enumerate(logs) if re.match(r"INFO NLI claim verifier warmed up \(\d+\.\d s\)", m))
    assert start < done
    assert not any("NLI verifier warmup failed" in m for m in logs)


async def test_nli_warmup_reports_the_lexical_fallback(monkeypatch, _no_other_models, logs):
    from app import main
    from app.services.verification import nli

    monkeypatch.setattr(nli, "get_nli", lambda: None)
    await main._warmup_models()

    assert any(m.startswith("INFO Loading NLI claim verifier:") for m in logs)
    assert any(m.startswith("WARNING NLI claim verifier unavailable") for m in logs)
    assert not any("warmed up" in m and "NLI" in m for m in logs)


async def test_nli_warmup_failure_stays_non_fatal(monkeypatch, _no_other_models, logs):
    from app import main
    from app.services.verification import nli

    def broken():
        raise OSError("download failed")

    monkeypatch.setattr(nli, "get_nli", broken)
    await main._warmup_models()  # must not raise: startup continues

    assert any(m.startswith("WARNING NLI verifier warmup failed (non-fatal): download failed") for m in logs)
