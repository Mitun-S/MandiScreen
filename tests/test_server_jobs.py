"""What the server does by itself: newer pages, notifications, backups; and the owner's reviews. No network is used."""
from __future__ import annotations

import base64
import copy
import datetime as dt
import io
import json
import sqlite3
import sys
import tarfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import backup, cloud, fresh, jobs, push, reviews, site, votes
from server.models import models
from server.published import SITE
from tests.test_site_server import call

PHONE = "https://fcm.googleapis.com/fcm/send/abc"
MARKETS = ["mh-lasalgaon", "tomato-ka-kadur"]
LOOK = next(c["market"] for c in SITE.cases["cases"])
TOKEN = "a-long-enough-test-token"


# ── Newer pages ──────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def release() -> dict[str, bytes]:
    """The pages in git, packed the way pipeline/keep.py packs them."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", compresslevel=1) as tar:
        tar.add(ROOT / fresh.keep.PAGES, arcname=fresh.keep.PAGES, filter=lambda f: None if f.name.endswith("/today.json") else f)
    return {"pages.tar.gz": out.getvalue(), "refresh.json": json.dumps({"made": "2026-12-24T16:00:00+00:00", "crops": fresh.keep.new_pages()}).encode()}


@pytest.fixture()
def older_site(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A server whose built-in pages are from a month ago."""
    before, facts, holds = dict(SITE.__dict__), models().facts, dict(fresh.HOLDS)
    SITE.pages = copy.copy(SITE.pages)
    SITE.pages["onion"] = {**SITE.pages["onion"], "asOf": "2026-11-20"}
    yield
    SITE.__dict__.clear()
    SITE.__dict__.update(before)
    models().facts = facts
    if fresh.HOLDS["folder"] not in (None, holds["folder"]):
        fresh.shutil.rmtree(fresh.HOLDS["folder"], ignore_errors=True)
    fresh.HOLDS.update(holds)


def server_for(files: dict[str, bytes], asked: list[str] | None = None) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[1]
        if asked is not None:
            asked.append(name)
        return httpx.Response(200, content=files[name]) if name in files else httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(answer))


URL = "https://example.test/latest"


def test_newer_pages_are_taken_once_and_every_route_changes_over(release: dict[str, bytes], older_site: None, tmp_path: Path) -> None:
    app = site.build_app(tmp_path / "dist")  # a build without data: whatever /data serves comes from the download
    (tmp_path / "secret.txt").write_text("x")
    asked: list[str] = []
    assert SITE.pages["onion"]["asOf"] == "2026-11-20"
    assert fresh.update(server_for(release, asked), URL) is True
    want = json.loads(release["refresh.json"])["crops"]["onion"]["asOf"]
    assert SITE.pages["onion"]["asOf"] == want and SITE.folder.is_relative_to(fresh.HOLDS["folder"])
    assert call(app, "GET", "/api/v1/crops").json()["crops"][0]["asOf"] == want
    assert call(app, "GET", "/data/index.json").json()["asOf"] == want
    assert call(app, "GET", f"/api/v1/markets/{LOOK}/explain").json()["id"] == LOOK
    for bad in ("/data/../secret.txt", "/data/%2e%2e/secret.txt", "/data/nothing.json", "/data/series"):
        assert call(app, "GET", bad).status_code == 404
    assert call(app, "GET", "/data/today.json").json() == {"markets": {}}
    asked.clear()
    assert fresh.update(server_for(release, asked), URL) is False and asked == ["refresh.json"]  # nothing newer: nothing downloaded


def test_off_without_a_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PAGES_URL", raising=False)
    assert fresh.update(httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail("asked")))) is False


def packed(*entries: tuple[str, bytes | None]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            if data is None:
                info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
            else:
                info.size = len(data)
            tar.addfile(info, io.BytesIO(data or b""))
    return out.getvalue()


@pytest.mark.parametrize("pages", [packed(("../../outside.txt", b"x")), packed((f"{fresh.keep.PAGES}/../../../x", b"x")), packed((f"{fresh.keep.PAGES}/link", None)),
                                   packed(("web/public/database/x", b"x")), packed((f"{fresh.keep.PAGES}/index.json", b"{}")), b"not a tar file"],
                         ids=["outside", "dots", "link", "other folder", "empty pages", "damaged"])
def test_a_bad_download_changes_nothing(pages: bytes, release: dict[str, bytes], older_site: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fresh.tempfile, "tempdir", str(tmp_path))
    with pytest.raises((fresh.Unfit, KeyError, OSError, tarfile.TarError)):
        fresh.update(server_for({**release, "pages.tar.gz": pages}), URL)
    assert SITE.pages["onion"]["asOf"] == "2026-11-20" and fresh.HOLDS["folder"] is None
    assert list(tmp_path.iterdir()) == []  # nothing left behind


def test_pages_that_lose_markets_or_break_a_type_are_refused(older_site: None) -> None:
    today = dt.date.today().isoformat()
    new = copy.copy(SITE)
    new.pages = {c: {**p, "asOf": today} for c, p in SITE.pages.items()}
    fresh.check(new, SITE, today)
    new.pages = {**new.pages, "tomato": {**new.pages["tomato"], "markets": new.pages["tomato"]["markets"][:50]}}
    with pytest.raises(fresh.Unfit, match="tomato: live markets fell"):
        fresh.check(new, SITE, today)
    odd = copy.copy(SITE)
    odd.markets = {MARKETS[0]: {**SITE.markets[MARKETS[0]], "surprise": 1}}
    with pytest.raises(fresh.msgspec.ValidationError):
        fresh.check(odd, SITE, today)


# ── Notifications ────────────────────────────────────────────────────────────
def news(ident: str, found: str, made: str = "2026-12-24") -> dict[str, Any]:
    return {"made": made, "alerts": [{"market": ident, "found": found}]}


def phones(said: dict[str, int], seen: list[httpx.Request]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(said.get(str(r.url), 201))))


def test_one_empty_signed_message_per_phone_and_only_for_news(tmp_path: Path) -> None:
    box = push.Push(tmp_path / "db.sqlite", "mailto:owner@example.org")
    assert box.follow(PHONE, [*MARKETS, MARKETS[0]], "2026-12-23") == 2
    seen: list[httpx.Request] = []
    assert box.send(news(MARKETS[0], "2026-12-23"), phones({}, seen))["sent"] == 0  # already out when they subscribed
    assert box.send(news("mh-other", "2026-12-24"), phones({}, seen))["sent"] == 0
    assert box.send(news(MARKETS[0], "2026-12-24"), phones({}, seen))["sent"] == 1
    assert box.send(news(MARKETS[0], "2026-12-24"), phones({}, seen))["sent"] == 0  # told once
    [r] = seen
    assert r.content == b"" and r.headers["ttl"] == "86400"
    token, key = (p.split("=", 1)[1] for p in r.headers["authorization"].removeprefix("vapid ").split(", "))
    raw = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
    head, body, signature = token.split(".")
    claims = json.loads(raw(body))
    assert claims["aud"] == "https://fcm.googleapis.com" and claims["sub"] == "mailto:owner@example.org"
    assert 0 < claims["exp"] - dt.datetime.now().timestamp() <= 86_400
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw(key))
    s = raw(signature)
    public.verify(encode_dss_signature(int.from_bytes(s[:32], "big"), int.from_bytes(s[32:], "big")), f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    assert push.Push(tmp_path / "db.sqlite", "https://example.org").public == box.public  # the key survives a restart


def test_a_phone_that_left_is_forgotten_and_a_failure_is_tried_again(tmp_path: Path) -> None:
    box, other = push.Push(tmp_path / "db.sqlite", "https://example.org"), "https://updates.push.services.mozilla.com/wpush/v2/x"
    box.follow(PHONE, MARKETS, "")
    box.follow(other, MARKETS, "")
    did = box.send(news(MARKETS[0], "2026-12-24"), phones({PHONE: 410, other: 503}, []))
    assert did == {"sent": 0, "gone": 1, "failed": 1}
    assert box.send(news(MARKETS[0], "2026-12-24"), phones({}, [])) == {"sent": 1, "gone": 0, "failed": 0}
    assert box.follow(other, [], "") == 0
    with sqlite3.connect(box.path) as db:
        assert db.execute("SELECT COUNT(*) FROM alert_subscriptions").fetchone() == (0,)


def test_only_real_push_services_are_ever_called() -> None:
    assert push.allowed(PHONE) and push.allowed("https://db5p.notify.windows.com/w/?token=x") and push.allowed("https://web.push.apple.com/abc")
    for bad in ("http://fcm.googleapis.com/x", "https://fcm.googleapis.com.evil.test/x", "https://evil.test/fcm.googleapis.com", "https://fcm.googleapis.com@evil.test/",
                "https://127.0.0.1/", "https://169.254.169.254/latest", "https://fcm.googleapis.com:8443/x", "https://a.b.notify.windows.com/", "file:///etc/passwd", "https://["):
        assert not push.allowed(bad), bad


def test_the_subscription_route(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = site.build_app()
    send = lambda **body: call(app, "POST", "/api/v1/alerts/subscription", json=body)  # noqa: E731
    monkeypatch.setattr(push, "STORE", None)
    assert send(endpoint=PHONE, markets=MARKETS).status_code == 404 and call(app, "GET", "/api/health").json()["push"] is None
    monkeypatch.setattr(push, "STORE", push.Push(tmp_path / "db.sqlite", "https://example.org"))
    assert send(endpoint=PHONE, markets=MARKETS).json() == {"ok": True, "markets": 2}
    assert send(endpoint="https://evil.test/hook", markets=MARKETS).status_code == 422
    assert send(endpoint=PHONE, markets=["no-such-market"]).status_code == 404
    assert send(endpoint=PHONE, markets=MARKETS * 30).status_code == 422
    assert len(call(app, "GET", "/api/health").json()["push"]) == 87


# ── Cases and reviews ────────────────────────────────────────────────────────
def test_a_case_is_closed_only_by_the_owner_and_the_log_stays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = site.build_app()
    path = f"/api/v1/cases/{LOOK}"
    assert call(app, "GET", path).json()["state"] == "waiting for a person"
    assert call(app, "GET", "/api/v1/cases/mh-lasalgaon").status_code == 404
    review = lambda token, market=LOOK, **body: call(app, "POST", f"/api/v1/cases/{market}/review", json={"outcome": "asked_market", **body}, headers={"authorization": f"Bearer {token}"})  # noqa: E731
    monkeypatch.setattr(reviews, "STORE", None)
    assert review(TOKEN).status_code == 404
    monkeypatch.setattr(reviews, "STORE", reviews.Reviews(tmp_path / "db.sqlite"))
    monkeypatch.delenv("REVIEW_TOKEN", raising=False)
    assert review("").status_code == 401  # no token set on the server: nobody is the owner
    monkeypatch.setenv("REVIEW_TOKEN", "short")
    assert review("short").status_code == 401
    monkeypatch.setenv("REVIEW_TOKEN", TOKEN)
    assert review("wrong").status_code == 401 and call(app, "GET", "/api/v1/audit").status_code == 401
    assert review(TOKEN, market="mh-lasalgaon").status_code == 404 and review(TOKEN, outcome="guilty").status_code == 422
    assert review(TOKEN, note="They sent three receipts.").json()["outcome"] == "asked_market"
    assert review(TOKEN, outcome="ordinary_reason").status_code == 200
    got = call(app, "GET", path).json()
    assert got["state"] == "reviewed" and got["review"]["outcome"] == "ordinary_reason" and "receipts." not in json.dumps(got["review"])
    log = call(app, "GET", "/api/v1/audit", headers={"authorization": f"Bearer {TOKEN}"}).json()
    assert [x["outcome"] for x in log] == ["ordinary_reason", "asked_market"] and log[1]["note"] == "They sent three receipts."
    assert TOKEN not in json.dumps(log)


# ── Backups ──────────────────────────────────────────────────────────────────
def test_a_backup_comes_back_whole_without_the_voters_hashes(tmp_path: Path) -> None:
    db = tmp_path / "votes.sqlite"
    store = votes.Votes(db)
    for i in range(20):
        store.add(MARKETS[0], i % 3 > 0, f"person {i}", "2026-12-24")
    push.Push(db, "https://example.org").follow(PHONE, MARKETS, "")
    to = cloud.Folder(tmp_path / "copies")
    name = backup.make(db, to, "2026-12-24")
    rows = backup.restore(name, to, tmp_path / "back" / "new.sqlite")
    assert rows["votes"] == 20 and rows["alert_subscriptions"] == 2 and rows["seen"] == rows["salts"] == 0
    assert votes.Votes(tmp_path / "back" / "new.sqlite").totals() == store.totals()
    with sqlite3.connect(db) as live_db:
        salt = live_db.execute("SELECT salt FROM salts").fetchone()[0]  # the site's own file keeps its two days
    assert salt.encode() not in (tmp_path / "back" / "new.sqlite").read_bytes()
    with pytest.raises(FileExistsError):
        backup.restore(name, to, db)


def test_fourteen_backups_are_kept_and_nothing_else_is_touched(tmp_path: Path) -> None:
    db, to = tmp_path / "votes.sqlite", cloud.Folder(tmp_path / "copies")
    votes.Votes(db)
    to.put("someone-elses.txt", b"x")
    for day in range(1, 18):
        backup.make(db, to, f"2026-12-{day:02}")
    assert len(backup.ours(to)) == 14 and backup.ours(to)[0].endswith("2026-12-04.sqlite.gz") and "someone-elses.txt" in to.names()


def test_the_hourly_round_backs_up_once_a_day_and_one_failure_stops_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    votes.Votes(tmp_path / "votes.sqlite")
    monkeypatch.setenv("FEEDBACK_DB", str(tmp_path / "votes.sqlite"))
    monkeypatch.setenv("BACKUP_TO", f"file:{tmp_path / 'copies'}")
    monkeypatch.setitem(jobs.STEPS, "newer pages", lambda: 1 / 0)
    first = jobs.once()
    assert first["newer pages"] == "failed: ZeroDivisionError" and first["backup"].startswith("mandiscreen-")
    assert jobs.once()["backup"] is None
