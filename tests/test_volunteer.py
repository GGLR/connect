import secrets
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.admin import admin
from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.complaint import ComplaintCategory
from app.models.user import User
from app.services import intake


def test_krt(tmp_path, monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "letters.db"))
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

    async def noop(*args):
        pass

    monkeypatch.setattr(intake, "notify", noop)
    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    path = "/sukarelawan/permohonan"
    url = "/admin/sukarelawan/1/surat/1"
    data = dict(
        name="KRT Meru",
        phone="0123456789",
        location="Meru",
        activity_type="gotong_royong",
        activity_date="2027-01-30",
        volunteers_needed="5",
        description="Ujian",
        consent="true",
        submission_key=secrets.token_hex(32),
    )
    buf = BytesIO()
    Image.new("RGB", (12, 12)).save(buf, "PNG")
    pic = ("photo", ("letter.png", buf.getvalue(), "image/png"))
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        c.portal.call(init)

        def submit(files=None, **kw):
            return c.post(
                path, data={**data, **kw}, files=files, headers={"accept": "application/json"}
            )

        def fresh(**kw):
            return submit(submission_key=secrets.token_hex(32), **kw)

        try:
            page = c.get(path).text
            assert "Nama KRT" in page and "Surat Permohonan daripada KRT" in page
            assert 'id="error-phone"' in page and 'id="spinner"' in page
            with monkeypatch.context() as m:
                m.setattr(settings, "VERCEL_ENV", "production")
                assert submit().status_code == 403
            assert submit(consent="false").status_code == 422
            assert submit([("photo", ("bad.jpg", b"<html>", "image/jpeg"))]).status_code == 422
            assert submit([pic] * 5).status_code == 422
            assert (
                submit([("photo", ("huge.jpg", b"a" * 4200000, "image/jpeg"))]).status_code == 413
            )
            for _ in range(2):
                assert submit([pic] * 4).json() == {"accepted": True}
            assert submit().status_code == 409
            assert fresh(phone="+60123456789").status_code == 200
            blocked = fresh(phone="0131234567")
            assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0
            assert (
                c.post(
                    "/aduan/baru",
                    data={**data, "category": "drainage"},
                    headers={"accept": "application/json"},
                ).status_code
                == 200
            )
            c.cookies.clear()
            c.get(path)
            assert fresh().status_code == 429
            assert fresh(phone="0131234567").status_code == 200
            assert c.get(url).status_code == 303
            monkeypatch.setitem(
                app.dependency_overrides,
                admin,
                lambda: User(
                    id=1, email="admin@example.invalid", role="admin", password_hash="unused"
                ),
            )
            listing = c.get("/admin/sukarelawan").text
            assert url in listing and "KRT Meru" in listing
            response = c.get(url)
            assert response.headers["content-type"] == "image/jpeg"
            assert "no-store" in response.headers["cache-control"]
            assert Image.open(BytesIO(response.content)).format == "JPEG"
            assert c.get(url[:-1] + "4").status_code == 200
            assert c.get(url.replace("/1/", "/2/")).status_code == 404
        finally:
            c.portal.call(engine.dispose)
