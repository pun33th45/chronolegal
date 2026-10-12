"""scripts/create_demo_user.py: creates through UserService (same hashing as
sign-up), updates instead of duplicating, never makes an admin. Fakes only."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.security import verify_password

spec = importlib.util.spec_from_file_location(
    "create_demo_user", Path(__file__).resolve().parents[2] / "scripts" / "create_demo_user.py"
)
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


class FakeDB:
    def __init__(self, users):
        self.users, self.commits = users, 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def commit(self):
        self.commits += 1


class FakeService:
    def __init__(self, db):
        self.db = db

    async def get_by_email(self, email):
        return next((u for u in self.db.users if u.email == email), None)

    async def get_by_username(self, name):
        return next((u for u in self.db.users if u.username == name), None)

    async def create(self, payload):
        from app.core.security import hash_password

        u = SimpleNamespace(email=payload.email, username=payload.username, full_name=payload.full_name,
                            hashed_password=hash_password(payload.password), is_active=True, is_admin=False)
        self.db.users.append(u)
        return u


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB([SimpleNamespace(email="other@example.com", username="demo", full_name=None,
                                   hashed_password="x", is_active=True, is_admin=False)])
    monkeypatch.setattr(script, "AsyncSessionLocal", lambda: fake)
    monkeypatch.setattr(script, "UserService", FakeService)

    async def no_dispose():
        return None

    monkeypatch.setattr(script, "engine", SimpleNamespace(dispose=no_dispose))
    return fake


async def test_creates_then_updates_without_duplicating(db):
    assert await script.main("demo@example.com", "Fixture1Pass", "Demo User", None) == 0
    demo = [u for u in db.users if u.email == "demo@example.com"]
    assert len(demo) == 1
    assert demo[0].username == "demo2"  # "demo" was taken by another account
    assert verify_password("Fixture1Pass", demo[0].hashed_password) and demo[0].is_admin is False

    demo[0].is_admin = True  # even if someone promoted it, a re-run demotes it
    assert await script.main("demo@example.com", "Fixture2Pass", "Demo User", None) == 0
    demo = [u for u in db.users if u.email == "demo@example.com"]
    assert len(demo) == 1 and demo[0].is_admin is False
    assert verify_password("Fixture2Pass", demo[0].hashed_password)


async def test_weak_password_is_rejected_like_sign_up(db, capsys):
    assert await script.main("demo@example.com", "weakpass", "Demo User", None) == 1
    assert "uppercase" in capsys.readouterr().out
    assert not any(u.email == "demo@example.com" for u in db.users)
