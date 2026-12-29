from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.admin import admin
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.user import User


def test_activity_permissions_and_publication(tmp_path, monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "activities.db"))
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session():
        async with factory() as db:
            yield db

    user = User(id=1, role="admin", email="admin@example.org", password_hash="unused")

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as db:
            db.add(user)
            await db.commit()

    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    url = "https://testserver"
    headers = {"origin": url}
    base = "/admin/aktiviti"
    public = "/aktiviti"
    new = base + "/baru"
    img = BytesIO()
    Image.new("RGB", (60, 40)).save(img, "JPEG")
    data = dict(
        title="Bersih Meru",
        category="Gotong-royong",
        day="2025-02-16",
        location="Dewan",
        starts="08:00",
        ends="10:00",
        attendance="28",
        action="draft",
        details="<b>Gotong</b>",
    )
    with TestClient(app, base_url=url, follow_redirects=False) as c:
        c.portal.call(init)
        c.get("/admin/login")
        headers["X-CSRF-Token"] = c.cookies["__Host-csrf"]
        assert "Belum ada aktiviti" in c.get(public).text
        assert c.get(base).status_code == 303
        assert c.post(new, headers=headers, data=data).status_code == 303
        monkeypatch.setitem(app.dependency_overrides, admin, lambda: user)
        assert c.get(new).status_code == 200
        assert c.post(new, data=data).status_code == 403
        assert (
            c.post(
                new, headers=headers, data=data, files={"photos": ("bad.jpg", b"bad", "image/jpeg")}
            ).status_code
            == 422
        )
        photos = [("photos", ("pic.jpg", img.getvalue(), "image/jpeg"))] * 2
        assert c.post(new, headers=headers, data=data, files=photos).status_code == 303
        assert "Bersih Meru" in c.get(base).text
        assert "Bersih Meru" not in c.get(public).text
        assert c.get(public + "/gambar/1").status_code == 404
        assert c.get(base + "/gambar/1").status_code == 200
        edit = base + "/1"
        assert "Bersih Meru" in c.get(edit).text
        data.update(action="publish", title="Program Meru")
        assert c.post(edit, headers=headers, data=data).status_code == 303
        monkeypatch.delitem(app.dependency_overrides, admin)
        result = c.get(public)
        assert "Program Meru" in result.text and "28" in result.text and "&lt;b&gt;" in result.text
        assert c.get(public + "/gambar/1").headers["content-type"] == "image/jpeg"
        assert c.get(base + "/gambar/2").status_code == 303
        monkeypatch.setitem(app.dependency_overrides, admin, lambda: user)
        assert c.post(edit, headers=headers, data=dict(data, remove="1")).status_code == 303
        assert c.get(public + "/gambar/1").status_code == 404
        assert c.get(public + "/gambar/2").status_code == 200
        assert c.post(edit, headers=headers, data=dict(data, action="draft")).status_code == 303
        assert "Program Meru" not in c.get(public).text
        assert c.get(public + "/gambar/2").status_code == 404
        c.portal.call(engine.dispose)
