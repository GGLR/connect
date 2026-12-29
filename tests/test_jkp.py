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
    from app.api import jkp

    data = dict(
        facebookUrl=jkp.PROFILE_URL,
        pageName="Halim-Redzuan",
        postId="123456",
        time="2026-02-21T20:00:00Z",
        text="Gotong-royong\n<script>dummy</script>",
        url="https://www.facebook.com/permalink.php?story_fbid=pfbid012345&id=61585932938642",
    )

    async def fake(token, after):
        return [data, data, dict(data, postId="123457", facebookUrl="other")]

    monkeypatch.setenv("JKP_APIFY_TOKEN", "fake")
    monkeypatch.setattr(jkp, "fetch_feed", fake)
    with TestClient(app, base_url=origin, follow_redirects=False) as c:
        c.portal.call(setup)
        assert c.get(home).status_code == 303
        assert c.post(home).status_code == 405
        page = c.get(pub)
        assert page.text.count("<article>") == 1 and "<script>dummy" not in page.text
        assert "22 Feb 2026" in page.text and "data-source=" in page.text
        assert c.get(pub).text.count("<article>") == 1
        monkeypatch.setitem(app.dependency_overrides, admin, lambda: user)
        html = c.get(home + "?year=2026").text
        assert "Sunting" not in html and "Muat turun PDF" in html
        assert c.get(home + "/laporan.pdf?year=2026").content.startswith(b"%PDF")
        assert "www.facebook.com" not in c.get("/aktiviti").headers["content-security-policy"]


def test_no_token(monkeypatch):
    monkeypatch.delenv("JKP_DATABASE_URL", raising=False)
    with TestClient(app, base_url="https://testserver") as c:
        assert "Menunggu sambungan Facebook" in c.get("/jkp-42b").text
