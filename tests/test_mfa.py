import re
import secrets
import time
from datetime import UTC, datetime, timedelta

import pyotp
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.admin import COOKIE, PENDING
from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.portal import AdminFactor
from app.models.user import User
from app.services import admin_mfa as mfa


def test_second_factor(tmp_path, monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "factor.db"))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(settings, "ADMIN_TOTP_KEY", Fernet.generate_key().decode())
    params = dict(email="local@example.invalid", password=secrets.token_urlsafe(32))
    seed = pyotp.random_base32()
    recovery = mfa.recovery_codes()

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as db:
            db.add(
                User(
                    id=1,
                    email=params["email"],
                    role="admin",
                    password_hash=hash_password(params["password"]),
                )
            )
            await db.flush()
            db.add(
                AdminFactor(
                    user_id=1,
                    encrypted_seed=mfa.cipher().encrypt(("1:" + seed).encode()).decode(),
                    recovery_hashes=" ".join(map(mfa.code_hash, recovery)),
                )
            )
            await db.commit()

    async def expire():
        async with factory() as db:
            await db.execute(
                update(AdminFactor).values(
                    challenge_expires=datetime.now(UTC) - timedelta(minutes=1)
                )
            )
            await db.commit()

    async def session():
        async with factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    url = "https://testserver"
    with TestClient(app, base_url=url, follow_redirects=False) as client:
        client.portal.call(init)
        client.get("/admin/login")
        headers = {"origin": url, "X-CSRF-Token": client.cookies["__Host-csrf"]}

        def login():
            r = client.post("/admin/login", data=params, headers=headers)
            assert r.headers["location"] == "/admin/2fa" and COOKIE not in client.cookies
            assert client.get("/admin/dashboard").status_code == 303

        def verify(code):
            return client.post("/admin/2fa", data={"code": code}, headers=headers)

        def logout():
            assert client.post("/admin/logout", headers=headers).status_code == 303

        assert verify(recovery[0]).status_code == 303
        login()
        client.portal.call(expire)
        assert verify(recovery[0]).headers["location"] == "/admin/login"
        login()
        code = pyotp.TOTP(seed).now()
        assert verify(code).headers["location"] == "/admin/dashboard"
        assert PENDING not in client.cookies
        logout()
        login()
        assert "tidak sah" in verify(code).text
        assert COOKIE not in client.cookies
        assert verify(recovery[0]).status_code == 303
        assert COOKIE not in client.cookies
        page = client.get("/admin/2fa")
        next_seed = re.search(r'id="manual-key"[^>]*>([A-Z2-7]+)<', page.text)[1]
        assert next_seed != seed
        enrolled = verify(pyotp.TOTP(next_seed).now())
        assert "2FA sudah aktif" in enrolled.text
        assert client.get("/admin/dashboard").status_code == 200
        logout()
        login()
        for invalid in [recovery[0], recovery[1], "bad", "bad", "bad"]:
            assert "tidak sah" in verify(invalid).text
        assert "Had percubaan" in verify(pyotp.TOTP(next_seed).at(time.time() + 30)).text
        assert COOKIE not in client.cookies
        client.portal.call(engine.dispose)
