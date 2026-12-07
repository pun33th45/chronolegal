"""RERANKER_INT8: the same cross-encoder with int8 transformer weights; the
classification head stays fp32, and false keeps the fp32 baseline."""

from types import SimpleNamespace

import torch

from app.core.config import settings
from app.services.ai import reranker


class _Body(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.layer = torch.nn.Linear(8, 8)


class _Model(torch.nn.Module):
    base_model_prefix = "bert"

    def __init__(self):
        super().__init__()
        self.bert = _Body()
        self.classifier = torch.nn.Linear(8, 1)


def _encoder():
    return SimpleNamespace(model=_Model())


def _is_int8(m):
    return "quantized" in type(m).__module__


def test_quantize_encoder_quantizes_the_transformer_but_not_the_head():
    enc = reranker.quantize_encoder(_encoder())
    assert _is_int8(enc.model.bert.layer)
    assert isinstance(enc.model.classifier, torch.nn.Linear) and not _is_int8(enc.model.classifier)


def test_setting_selects_int8_or_the_fp32_baseline(monkeypatch):
    monkeypatch.setattr(reranker, "CrossEncoder", lambda name, max_length: _encoder())
    for flag, expect_int8 in ((True, True), (False, False)):
        monkeypatch.setattr(settings, "RERANKER_INT8", flag)
        reranker._get_cross_encoder.cache_clear()
        try:
            assert _is_int8(reranker._get_cross_encoder().model.bert.layer) is expect_int8
        finally:
            reranker._get_cross_encoder.cache_clear()


def test_int8_is_the_default():
    assert settings.RERANKER_INT8 is True
