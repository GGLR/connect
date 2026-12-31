"""Account flow on an isolated DB. SQL functions use test doubles for SQLite."""

import re
import secrets
from datetime import UTC, datetime, timedelta

import pyotp
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.accounts import require_enrollment_open
from app.api.admin import COOKIE, digest
from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.portal import AdminFactor, AdminSession
from app.models.user import User


class StaffSession(AsyncSession):
    async def scalar(self, statement, *args, **kwargs):
        op = statement.selected_columns[0] if hasattr(statement, "selected_columns") else None
        name = getattr(op, "name", None)
        if name == "meru_manage_staff":
            sid, action, uid, email, role, key = [v.value for v in op.clauses]
            assert (await self.get(AdminSession, sid)).user_id == 1
            if action == "invite":
                member = User(email=email, role=role, password_hash="invite:" + key)
                self.add(member)
                await self.flush()
                self.add(AdminFactor(user_id=member.id, activation_hash=key))
                return member.id
            member = await self.get(User, uid)
            if member.role == "admin":
                return None
            if action == "access":
                member.role = role
            elif action == "disable":
                member.is_active = False
            await self.execute(delete(AdminSession).where(AdminSession.user_id == uid))
            return uid
        if name == "meru_accept_staff":
            uid, key, pw = [v.value for v in op.clauses]
            member = await self.get(User, uid)
            assert member.password_hash == "invite:" + key
            member.password_hash = pw
            await self.flush()
            return uid
        return await super().scalar(statement, *args, **kwargs)


def test_enrollment_closed():
    url = "https://testserver"
    with TestClient(app, base_url=url, follow_redirects=False) as c:
        assert c.get("/admin/login").status_code == 200
        headers = {"origin": url, "x-csrf-token": c.cookies["__Host-csrf"]}
        for path in ("/admin/akaun", "/admin/aktif"):
            assert c.get(path).status_code == 404
            assert c.post(path, headers=headers, data={"action": "invite"}).status_code == 404


def test_accounts(tmp_path, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, require_enrollment_open, lambda: None)
    engine = create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "staff.db"))
    factory = async_sessionmaker(engine, class_=StaffSession, expire_on_commit=False)
    monkeypatch.setattr(settings, "ADMIN_TOTP_KEY", Fernet.generate_key().decode())
    token = secrets.token_urlsafe(40)

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as db:
            db.add(User(id=1, email="owner@example.com", role="admin", password_hash="unused"))
            db.add(
                AdminSession(
                    digest=digest("mfa:" + token),
                    user_id=1,
                    last_seen=datetime.now(UTC),
                    expires=datetime.now(UTC) + timedelta(hours=2),
                )
            )
            await db.commit()

    async def session():
        async with factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    url = "https://testserver"
    path = "/admin/akaun"
    with TestClient(app, base_url=url, follow_redirects=False) as c:
        c.portal.call(init)
        try:
            assert c.get(path).headers["location"] == "/admin/login"
            assert path not in c.get("/admin/login").text
            c.cookies.set(COOKIE, token)
            assert "Jemput admin baharu" in c.get(path).text
            assert path not in c.get("/admin/dashboard").text

            def submit(route, **data):
                return c.post(
                    route,
                    headers={"origin": url, "x-csrf-token": c.cookies["__Host-csrf"]},
                    data=data,
                )

            email = "staff@example.com"
            assert c.post(path, data={"action": "invite"}).status_code == 403
            assert submit(path, action="invite", email=email, access="admin").status_code == 422
            response = submit(path, action="invite", email=email, access="case_reader")
            key = re.search(r'id="invite-code">([0-9A-F]{32})<', response.text)[1]
            assert key not in c.get(path).text
            owner = c.cookies.copy() if hasattr(c.cookies, "copy") else dict(c.cookies)
            c.cookies.clear()
            c.get("/admin/aktif")
            password = secrets.token_urlsafe(24)

            def activate(code):
                return submit("/admin/aktif", email=email, password=password, code=code)

            assert "tidak sah" in activate("fake").text
            assert activate(key).headers["location"] == "/admin/2fa"
            assert c.get("/admin/dashboard").status_code == 303
            seed = re.search(r'id="manual-key"[^>]*>([^<]+)', c.get("/admin/2fa").text)[1]
            assert "2FA sudah aktif" in submit("/admin/2fa", code=pyotp.TOTP(seed).now()).text
            assert "sudah digunakan" in activate(key).text
            assert c.get("/admin/dashboard").status_code == 200
            for private in [path, "/admin/security", "/admin/sukarelawan", "/admin/aktiviti"]:
                assert c.get(private).status_code == 403
            assert submit(path, action="disable", target=1).status_code == 403
            assert submit("/admin/aduan/1", state="new").status_code == 403
            staff = dict(c.cookies)
            c.cookies.clear()
            c.cookies.update(owner)
            assert "2FA diaktifkan" in c.get(path + "?history=2").text
            assert submit(path, action="access", target=2, access="case_editor").status_code == 303
            c.cookies.clear()
            c.cookies.update(staff)
            assert c.get("/admin/dashboard").status_code == 303
            assert (
                submit("/admin/login", email=email, password=password).headers["location"]
                == "/admin/2fa"
            )
            c.cookies.clear()
            c.cookies.update(owner)
            assert submit(path, action="disable", target=2).status_code == 303
            c.cookies.clear()
            c.get("/admin/login")
            assert "tidak sah" in submit("/admin/login", email=email, password=password).text
        finally:
            c.portal.call(engine.dispose)
