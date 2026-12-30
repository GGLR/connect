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
        title = "JKP MBDK N42B MERU"
        assert f">{title}</a>" in page.text and f"<h1>{title}</h1>" in page.text
        assert f"Ikuti kegiatan {title} dan program khidmat masyarakat di sekitar Meru." in page.text
        assert "JKP N42B" not in page.text and "JKP 42B" not in page.text
        assert 'class="chip"' not in page.text
        assert "22 Feb 2026" in page.text and "data-source=" in page.text
        assert c.get(pub).text.count("<article>") == 1
        monkeypatch.setitem(app.dependency_overrides, admin, lambda: user)
        html = c.get(home + "?year=2026").text
        assert f"<h1>{title}</h1>" in html
        assert "Sunting" not in html and "Muat turun PDF" in html
        pdf = c.get(home + "/laporan.pdf?year=2026")
        assert pdf.content.startswith(b"%PDF")
        assert "JKP-N42B-" in pdf.headers["content-disposition"]
        assert "www.facebook.com" not in c.get("/aktiviti").headers["content-security-policy"]


def test_no_token(monkeypatch):
    monkeypatch.delenv("JKP_DATABASE_URL", raising=False)
    with TestClient(app, base_url="https://testserver") as c:
        assert "Menunggu sambungan Facebook" in c.get("/jkp-42b").text


def test_apify_read_only_without_database(monkeypatch):
    from app.api import jkp

    calls = []

    async def latest(token, after, *, run_limit):
        calls.append(run_limit)
        row = dict(
            facebookUrl=jkp.PROFILE_URL,
            pageName="Halim-Redzuan",
            postId="1234567",
            time="2026-12-21T12:10:00Z",
            text="Ujian komuniti",
        )
        return [row, row, dict(row, pageName="Unrelated", postId="5555555")]

    monkeypatch.delenv("JKP_DATABASE_URL", raising=False)
    monkeypatch.setenv("JKP_APIFY_TOKEN", "sample")
    monkeypatch.setattr(jkp, "fetch_feed", latest)
    monkeypatch.setattr(jkp, "_latest", (0.0, [], "pending"))
    with TestClient(app, base_url="https://testserver") as c:
        for _ in range(2):
            page = c.get("/jkp-42b")
            assert page.status_code == 200
            assert page.text.count("Ujian komuniti") == 1
        assert calls == [1]


def test_no_automatic_labels_on_long_posts(monkeypatch):
    from datetime import date

    from app.api import jkp

    async def feed(db):
        posts = [
            jkp.Post(
                day=date(2026, 12, 25),
                title=label,
                body="Catatan asal yang panjang. " * 8,
                category=label,
                source="https://www.facebook.com/61585932938642/posts/123456",
            )
            for label in ("Program komuniti", "Penyelesaian aduan")
        ]
        return posts, "ready"

    monkeypatch.setattr(jkp, "feed", feed)
    monkeypatch.delenv("JKP_DATABASE_URL", raising=False)
    with TestClient(app, base_url="https://testserver") as c:
        html = c.get("/jkp-42b").text
        assert "Program komuniti" not in html and "Penyelesaian aduan" not in html
        assert html.count("25 Dis 2026") == 2 and "Catatan asal" in html
        assert html.count("data-source=") == 2
