"""Create (or update) an email/password account, e.g. a demo account.

Uses the backend's own user-creation code (UserService.create with the
UserCreate schema), so the password goes through the same strength rules and
the same hashing as a normal sign-up. Safe to run again: if the email already
exists, that account's password and name are updated instead of creating a
duplicate. The account is always a non-admin, active user.

The password is taken from the command line (or prompted for with --prompt)
and is never written anywhere by this script.

Run from backend/:
    .venv/Scripts/python.exe scripts/create_demo_user.py tester@chronolegal-demo.com '<password>' --name "Demo User"
    .venv/Scripts/python.exe scripts/create_demo_user.py tester@chronolegal-demo.com --prompt --name "Demo User"
"""

import argparse
import asyncio
import getpass
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError  # noqa: E402

from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.schemas.user import UserCreate  # noqa: E402
from app.services.legal.user_service import UserService  # noqa: E402


async def free_username(svc: UserService, email: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_-]", "", email.split("@")[0])[:90] or "user"
    base = base if len(base) >= 3 else f"{base}_user"
    name, n = base, 1
    while await svc.get_by_username(name):
        n += 1
        name = f"{base}{n}"
    return name


async def main(email: str, password: str, full_name: str | None, username: str | None) -> int:
    async with AsyncSessionLocal() as db:
        svc = UserService(db)
        existing = await svc.get_by_email(email)
        try:
            # Same validation as sign-up (email format, password strength).
            payload = UserCreate(
                email=email,
                username=username or (existing.username if existing else await free_username(svc, email)),
                full_name=full_name,
                password=password,
            )
        except ValidationError as e:
            print("Not created:", "; ".join(err["msg"] for err in e.errors()))
            return 1

        if existing:
            existing.hashed_password = hash_password(payload.password)
            if full_name is not None:
                existing.full_name = full_name
            existing.is_active = True
            existing.is_admin = False
            user, action = existing, "updated"
        else:
            user = await svc.create(payload)
            user.is_active = True
            user.is_admin = False
            action = "created"
        await db.commit()
        print(f"{action}: {user.email} (username {user.username}, name {user.full_name!r}, admin={user.is_admin})")
    await engine.dispose()
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("email")
    p.add_argument("password", nargs="?", help="omit and pass --prompt to type it instead")
    p.add_argument("--prompt", action="store_true", help="prompt for the password (keeps it out of shell history)")
    p.add_argument("--name", dest="full_name", help='display name, e.g. "Demo User"')
    p.add_argument("--username", help="default: derived from the email")
    a = p.parse_args()
    pw = getpass.getpass("Password: ") if a.prompt else a.password
    if not pw:
        p.error("give the password as an argument or use --prompt")
    sys.exit(asyncio.run(main(a.email, pw, a.full_name, a.username)))
