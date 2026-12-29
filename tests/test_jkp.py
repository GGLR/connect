from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.admin import admin
from app.api.jkp import jkp_db
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.jkp import JKPBase
from app.models.user import User


def test_jkp(tmp_path, monkeypatch):
    def dependency(factory):
        async def session():
            async with factory() as db:
                yield db

        return session

    async def setup():
        for base, dep in [(Base, get_db), (JKPBase, jkp_db)]:
            eng = create_async_engine(
                "sqlite+aiosqlite:///" + str(tmp_path / (base.__name__ + ".db"))
            )
            async with eng.begin() as conn:
                await conn.run_sync(base.metadata.create_all)

            monkeypatch.setitem(
                app.dependency_overrides,
                dep,
                dependency(async_sessionmaker(eng, expire_on_commit=False)),
            )

    origin = "https://testserver"
    pub = "/jkp-42b"
    home = "/admin" + pub
    user = User(id=1, email="test@example.org", role="admin", password_hash="unused")
    data = dict(
        source="https://www.facebook.com/61585932938642/posts/123456?fbclid=test",
        title="Bersih Meru",
        day="2025-01-05",
        body="Gotong-royong <script>dummy</script>",
        action="draft",
    )
    with TestClient(app, base_url=origin, follow_redirects=False) as c:
        c.portal.call(setup)
        assert c.get(home).status_code == 303
        assert c.get(home + "/laporan.pdf?year=2025").status_code == 303
        assert "Belum ada" in c.get(pub).text
        assert "www.facebook.com" not in c.get("/aktiviti").headers["content-security-policy"]
        monkeypatch.setitem(app.dependency_overrides, admin, lambda: user)
        assert c.get(home).status_code == 200
        assert c.post(home, data=data).status_code == 403
        c.headers.update({"origin": origin, "x-csrf-token": c.cookies["__Host-csrf"]})
        assert (
            c.post(
                home, data=dict(data, source="https://facebook.com.evil.org/posts/123")
            ).status_code
            == 422
        )
        assert c.post(home, data=data).status_code == 303
        assert c.post(home, data=data).status_code == 409
        assert data["title"] not in c.get(pub).text
        assert data["title"] in c.get(home + "?edit=1").text
        assert c.post(home + "/1/status", data={"action": "publish"}).status_code == 303
        page = c.get(pub)
        assert data["title"] in page.text and "fbclid" not in page.text
        assert "<script>dummy" not in page.text and "data-source=" in page.text
        assert "frame-src https://www.facebook.com" in page.headers["content-security-policy"]
        assert "Muat turun PDF" in c.get(home + "?year=2025").text
        assert c.get(home + "/laporan.pdf?year=2025&month=1").content.startswith(b"%PDF")
        assert c.post(home + "/1/status", data={"action": "hide"}).status_code == 303
        assert data["title"] not in c.get(pub).text


def test_preview_without_credentials(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.delenv("JKP_DATABASE_URL", raising=False)
    monkeypatch.setitem(app.dependency_overrides, admin, lambda: User(id=1, role="admin"))
    with TestClient(app, base_url="https://testserver") as c:
        assert "Pratonton sementara" in c.get("/jkp-42b").text
        assert "disabled" in c.get("/admin/jkp-42b").text
