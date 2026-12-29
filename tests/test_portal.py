import re
import secrets
from io import BytesIO

import httpx
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.complaint import ComplaintCategory


def test_portal(tmp_path, monkeypatch):
    dburl = "sqlite+aiosqlite:///" + str(tmp_path / "portal.db")
    engine = create_async_engine(dburl)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def test_db():
        async with factory() as db:
            yield db

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as db:
            db.add(ComplaintCategory(name="drainage"))
            await db.commit()

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    url = "https://testserver"
    headers = {"origin": url}
    email = "admin@example.com"
    key = secrets.token_urlsafe(40)
    for k, v in dict(
        ADMIN_EMAIL=email,
        ADMIN_SETUP_KEY=key,
        EMAIL_WEBHOOK_SECRET=secrets.token_urlsafe(40),
        GOOGLE_SCRIPT_URL="https://test.invalid",
    ).items():
        monkeypatch.setattr(settings, k, v)
    sent = []
    monkeypatch.setattr(httpx._utils, "getproxies", lambda: {})

    async def send(self, url, json):
        sent.append(json)
        if len(sent) == 1:
            raise httpx.TimeoutException("test")
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(httpx.AsyncClient, "post", send)
    with TestClient(app, base_url=url, follow_redirects=False) as c:
        c.portal.call(init)
        c.get("/admin/login")
        headers["X-CSRF-Token"] = c.cookies["__Host-csrf"]
        assert c.get("/admin/dashboard").status_code == 303
        page = c.get("/aduan/baru").text
        assert "Saliran" in page and 'id="spinner"' in page
        token = re.search(r'name="submission_key" value="([a-f0-9]{64})"', page)[1]
        assert token not in c.get("/aduan/baru").text
        assert c.get("/admin/login").status_code == 200
        for path in ("/admin/setup", "/admin/login"):
            form = c.get(path)
            assert form.status_code == 200
            assert form.headers["referrer-policy"] == "strict-origin"
        assert c.get("/aduan/baru").headers["referrer-policy"] == "no-referrer"
        account = dict(email=email, password=secrets.token_urlsafe(24))
        for invalid in ("null", "https://unrelated.example"):
            assert (
                c.post(
                    "/admin/setup", data=dict(account, key=key), headers={"origin": invalid}
                ).status_code
                == 403
            )
        assert (
            c.post("/admin/setup", data=dict(account, key=key), headers=headers).status_code == 303
        )
        assert (
            c.post("/admin/setup", data=dict(account, key=key), headers=headers).status_code == 409
        )
        assert c.get("/admin/setup").headers["location"] == "/admin/login"
        assert c.post("/admin/login", data=account).status_code == 403
        data = dict(
            submission_key=secrets.token_hex(32),
            category="drainage",
            location="Jalan A",
            description="Ujian",
            phone="0123456789",
            name="Pengadu",
            consent="true",
        )
        assert c.post("/aduan/baru", data=dict(data, consent="false")).status_code == 422
        img = BytesIO()
        Image.new("RGB", (10, 10)).save(img, "JPEG")
        result = c.post(
            "/aduan/baru", data=data, files={"photo": ("a.jpg", img.getvalue(), "image/jpeg")}
        )
        assert result.status_code == 303, result.text
        ref = result.headers["location"].split("=")[-1]
        replay = c.post(
            "/aduan/baru",
            data=data,
            files={"photo": ("a.jpg", img.getvalue(), "image/jpeg")},
            headers={"accept": "application/json"},
        )
        assert replay.json() == {"reference": ref} and len(sent) == 1
        assert c.post("/aduan/baru", data=data).status_code == 409
        assert sent[0]["ref"] == ref and data["phone"] not in str(sent)
        assert c.get("/admin/aduan/1/foto").status_code == 303
        assert c.get("/admin/aduan/1/pdf").status_code == 303
        assert c.get("/admin/aduan/1/pdf?ringkas=true").status_code == 303
        assert c.post("/admin/login", data=account, headers=headers).status_code == 303
        assert ref in c.get("/admin/dashboard").text
        assert c.post("/admin/logout", headers={"origin": url}).status_code == 403
        assert "Pusat Keselamatan" in c.get("/admin/security").text
        assert c.get("/admin/security").headers["Content-Security-Policy"]
        assert c.get("/admin/dashboard", params={"q": "x" * 101}).status_code == 422
        assert "Cuba hantar semula" in c.get("/admin/dashboard").text
        assert "Gagal" in c.get("/admin/aduan/1").text
        assert c.get("/admin/aduan/1/foto").status_code == 200
        for _ in range(2):
            assert c.post("/admin/aduan/1/retry", headers=headers).status_code == 303
        assert len(sent) == 2
        assert "Cuba hantar semula" not in c.get("/admin/dashboard").text
        assert (
            c.post(
                "/admin/aduan/1", data=dict(state="closed", note="RAHSIA"), headers=headers
            ).status_code
            == 303
        )
        assert "RAHSIA" in c.get("/admin/aduan/1").text
        for suffix in ["", "?ringkas=true"]:
            export = c.get("/admin/aduan/1/pdf" + suffix)
            assert export.status_code == 200 and export.content.startswith(b"%PDF-")
            assert b"/Subtype /Image" in export.content
            assert "no-store" in export.headers["cache-control"]
            assert ref in export.headers["content-disposition"]
        assert c.get("/admin/aduan/999/pdf").status_code == 404
        result = c.post("/aduan/status", data=dict(ref=ref, phone=data["phone"]))
        assert "Selesai" in result.text and "RAHSIA" not in result.text
        assert c.post("/admin/logout", headers=headers).status_code == 303
        assert c.get("/admin/aduan/1").status_code == 303
        assert c.post("/api/complaints/", json=dict(data, category_id=1)).status_code == 201

        monkeypatch.setattr(settings, "GOOGLE_SCRIPT_URL", "")
        assert (
            c.post("/aduan/baru", data=dict(data, submission_key=secrets.token_hex(32))).status_code
            == 303
        )
        monkeypatch.setattr(settings, "GOOGLE_SCRIPT_URL", "https://test.invalid")
        assert c.post("/admin/login", data=account, headers=headers).status_code == 303
        assert c.get("/admin/aduan/3/pdf").status_code == 200
        assert "Hantar e-mel" in c.get("/admin/dashboard").text
        assert c.post("/admin/aduan/3/retry", headers=headers).status_code == 303
        assert "Hantar e-mel" not in c.get("/admin/dashboard").text
        assert "Dihantar" in c.get("/admin/aduan/3").text

        assert (
            c.post("/aduan/baru", data=dict(data, submission_key=secrets.token_hex(32))).status_code
            == 303
        )
        assert (
            c.post("/aduan/baru", data=dict(data, submission_key=secrets.token_hex(32))).status_code
            == 429
        )
        security = c.get("/admin/security")
        assert "Disekat · submit" in security.text and data["phone"] not in security.text

        sid = re.search(r'name="sid" value="(.*?)"', security.text)[1]
        assert (
            c.post("/admin/security/revoke", headers=headers, data={"sid": sid}).status_code == 303
        )
        assert c.get("/admin/security").status_code == 303

        async def failed_db():
            raise OperationalError("test", {}, Exception())

        monkeypatch.setitem(app.dependency_overrides, get_db, failed_db)
        assert c.post("/aduan/baru", data=data).status_code == 503
        c.portal.call(engine.dispose)


def test_turnstile(monkeypatch):
    monkeypatch.setattr(httpx._utils, "getproxies", lambda: {})
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", "public-test-key")
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", "private-test-key")

    async def check(self, url, data):
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"success": True, "hostname": data["response"]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", check)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        for path in ["/admin/login", "/aduan/status", "/sukarelawan/permohonan"]:
            response = c.get(path)
            assert (
                'class="cf-turnstile"' in response.text and "private-test-key" not in response.text
            )
        data = dict(
            submission_key=secrets.token_hex(32),
            name="Ali",
            phone="012345678",
            description="Ujian",
            location="Taman",
            category="other",
            consent="true",
        )
        assert c.post("/aduan/baru", data=data).status_code == 403
        data["cf-turnstile-response"] = "other.invalid"
        assert c.post("/aduan/baru", data=data).status_code == 403
        data["cf-turnstile-response"] = "connect-flame-zeta.vercel.app"
        monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)
        assert c.post("/aduan/baru", data=data).status_code == 503


def test_image_metadata():
    from app.services.intake import compress

    raw = BytesIO()
    metadata = Image.Exif()
    metadata[270] = "private"
    Image.new("RGB", (20, 20)).save(raw, "JPEG", exif=metadata)
    with Image.open(BytesIO(compress(raw.getvalue()))) as image:
        assert not image.getexif()
