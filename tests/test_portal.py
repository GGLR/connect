import re
import secrets
import time
from base64 import b64decode
from io import BytesIO

import httpx
import pyotp
from cryptography.fernet import Fernet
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
        ADMIN_TOTP_KEY=Fernet.generate_key().decode(),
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
        receipt = c.get(result.headers["location"])
        assert receipt.status_code == 200
        assert f'id="ref">{ref}<' in receipt.text
        assert 'id="copy-ref"' in receipt.text and 'id="share-pdf"' in receipt.text
        assert data["phone"] not in receipt.text and data["name"] not in receipt.text
        encoded = receipt.text.split("data:application/pdf;base64,")[1].split('"')[0]
        assert b64decode(encoded, validate=True).startswith(b"%PDF-")
        assert "no-store" in receipt.headers["cache-control"]
        for invalid in ["invalid", "MERU" + "0" * 24]:
            assert c.get("/aduan/terima?ref=" + invalid).headers["location"] == "/aduan/status"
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
        assert (
            c.post("/admin/login", data=account, headers=headers).headers["location"]
            == "/admin/2fa"
        )
        assert c.get("/admin/dashboard").status_code == 303
        assert "Aktifkan 2FA" in c.get("/admin/2fa").text

        def verify(code):
            return c.post("/admin/2fa", data={"code": code}, headers=headers)

        assert "manual-key" not in verify("wrong").text
        assert verify(key).status_code == 303
        qr = c.get("/admin/2fa")
        assert "no-store" in qr.headers["cache-control"] and "data:image/png" in qr.text
        seed = re.search(r'id="manual-key"[^>]*>([A-Z2-7]+)<', qr.text)[1]
        assert c.get("/admin/dashboard").status_code == 303
        assert c.post("/admin/2fa", data={"code": "123456"}).status_code == 403
        codes = re.findall(r"<code>([A-F0-9-]+)</code>", verify(pyotp.TOTP(seed).now()).text)
        assert len(set(codes)) == 10
        assert c.get("/admin/2fa").status_code == 303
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

        # A different resident on the same IP can still submit after the first two cases.
        c.cookies.delete("__Host-meru-intake")
        data = dict(data, phone="0133334444")
        monkeypatch.setattr(settings, "GOOGLE_SCRIPT_URL", "")
        assert (
            c.post("/aduan/baru", data=dict(data, submission_key=secrets.token_hex(32))).status_code
            == 303
        )
        monkeypatch.setattr(settings, "GOOGLE_SCRIPT_URL", "https://test.invalid")
        assert (
            c.post("/admin/login", data=account, headers=headers).headers["location"]
            == "/admin/2fa"
        )
        assert "manual-key" not in c.get("/admin/2fa").text
        assert verify(pyotp.TOTP(seed).at(time.time() + 30)).status_code == 303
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


def test_multiple_photos(tmp_path, monkeypatch):
    from app.api.admin import admin
    from app.models.user import User
    from app.services import intake

    engine = create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "photos.db"))
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session():
        async with factory() as db:
            yield db

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as db:
            db.add(ComplaintCategory(name="drainage"))
            await db.commit()

    calls = []

    async def notify(db, cid):
        calls.append(cid)

    monkeypatch.setattr(intake, "notify", notify)
    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    data = dict(
        category="drainage",
        location="Meru",
        description="Ujian",
        phone="0123456789",
        name="Ujian",
        consent="true",
        submission_key=secrets.token_hex(32),
    )
    files = []
    for i, color in enumerate(["red", "green", "blue", "yellow"]):
        image = BytesIO()
        Image.new("RGB", (30 + i, 40), color).save(image, "PNG")
        files.append(("photo", (str(i) + ".png", image.getvalue(), "image/png")))
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        c.portal.call(init)

        def send(images):
            return c.post("/aduan/baru", data=data, files=images)

        assert send(files + files[:1]).status_code == 422
        assert (
            send(files[:1] + [("photo", ("bad.png", b"invalid", "image/png"))]).status_code == 422
        )
        assert send([("photo", ("large.png", b"x" * 2000001, "image/png"))] * 2).status_code == 413
        assert not calls
        response = send(files)
        assert response.status_code == 303
        assert send(files).headers["location"] == response.headers["location"]
        assert send(files[::-1]).status_code == 409
        assert calls == [1]
        base = "/admin/aduan/1"
        assert c.get(base + "/foto?slot=2").status_code == 303
        user = User(id=1, email="admin@example.invalid", role="admin", password_hash="unused")
        monkeypatch.setitem(app.dependency_overrides, admin, lambda: user)
        assert "Gambar aduan (4)" in c.get(base).text
        for slot in range(1, 5):
            res = c.get(base + f"/foto?slot={slot}")
            assert res.status_code == 200 and "no-store" in res.headers["cache-control"]
            assert Image.open(BytesIO(res.content)).size == (29 + slot, 40)
        assert c.get(base + "/foto?slot=5").status_code == 404
        for variant in ("", "?ringkas=true"):
            report = c.get(base + "/pdf" + variant)
            assert report.status_code == 200 and report.content.count(b"/Subtype /Image") == 4
        c.portal.call(engine.dispose)
