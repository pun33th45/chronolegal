"""Source-file support for citations: PDF page per passage, keeping the
original upload, serving it, and removing it on delete. No real database."""

from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.services.ai.document_processor import DocumentProcessor

from tests.unit.test_case_delete import env  # noqa: F401  (shared fixture)


def test_passages_get_the_pdf_page_they_start_on():
    pages = ["Page one text.", "Page two begins here.", "Third page."]
    text = "\n".join(pages)
    starts = [0, len(pages[0]) + 1, len(pages[0]) + len(pages[1]) + 2]
    chunks = [
        ("Page one", {"start_char": 0}),
        ("two begins", {"start_char": text.index("two begins")}),
        ("Third page.", {"start_char": text.index("Third")}),
        ("begins here", {"start_char": -1}),  # offset unknown: located by text
    ]
    DocumentProcessor._assign_pages(chunks, text, starts)
    assert [m["page_number"] for _, m in chunks] == [1, 2, 3, 2]


def test_original_file_is_saved_and_found(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "uploads"))
    assert DocumentProcessor.original_path("upload_x_1") is None
    DocumentProcessor._save_original("upload_x_1", "Judgment.PDF", b"%PDF-1.4 test")
    path = DocumentProcessor.original_path("upload_x_1")
    assert path.name == "upload_x_1.pdf" and path.read_bytes() == b"%PDF-1.4 test"


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    return tmp_path


def test_file_endpoint_serves_the_original_pdf(env, uploads):  # noqa: F811
    (uploads / f"{env.owned}.pdf").write_bytes(b"%PDF-1.4 original")
    r = env.client.get(f"/api/v1/cases/{env.owned}/file")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content == b"%PDF-1.4 original"


def test_file_endpoint_404_without_a_stored_original(env, uploads):  # noqa: F811
    assert env.client.get("/api/v1/cases/seeded-case-1973/file").status_code == 404
    assert env.client.get("/api/v1/cases/does-not-exist/file").status_code == 404


def test_file_endpoint_requires_sign_in(env, uploads):  # noqa: F811
    from app.api.v1.endpoints.auth import get_current_user
    from app.main import app

    (uploads / f"{env.owned}.pdf").write_bytes(b"%PDF")
    del app.dependency_overrides[get_current_user]
    assert env.client.get(f"/api/v1/cases/{env.owned}/file").status_code == 401


def test_deleting_a_judgment_removes_its_original_file(env, uploads):  # noqa: F811
    stored = uploads / f"{env.owned}.pdf"
    stored.write_bytes(b"%PDF")
    assert env.client.delete(f"/api/v1/cases/{env.owned}").status_code == 204
    assert not stored.exists()


def test_citations_carry_the_page_number():
    from app.schemas.chat import Citation

    c = Citation(case_id="c", case_name="n", chunk_id="c__chunk_3", content="x", similarity_score=0.9, rank=1, page_number=4)
    assert c.model_dump()["page_number"] == 4
    assert SimpleNamespace(**c.model_dump()).page_number == 4
