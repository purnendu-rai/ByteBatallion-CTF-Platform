"""Event archive tests: archived CTF weeks stay viewable, new events start fresh."""

import re

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.flag_engine import sha256_hex
from app.main import app
from app.models import (
    Challenge,
    ConfigEntry,
    Event,
    HintUnlock,
    Solve,
    Submission,
    User,
)
from app.security import hash_password, login_rate_limiter, submission_rate_limiter

CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')
OLD_FLAG = "BB{old_event_flag}"
NEW_FLAG = "BB{new_event_flag}"


@pytest.fixture(autouse=True)
def _isolate():
    login_rate_limiter.reset_all()
    submission_rate_limiter.reset_all()
    db = SessionLocal()
    try:
        db.query(Solve).delete()
        db.query(Submission).delete()
        db.query(HintUnlock).delete()
        db.query(Challenge).delete()
        db.query(Event).delete()
        db.query(ConfigEntry).delete()
        db.query(User).delete()
        db.commit()
    finally:
        db.close()
    yield
    db = SessionLocal()
    try:
        db.query(Solve).delete()
        db.query(Submission).delete()
        db.query(HintUnlock).delete()
        db.query(Challenge).delete()
        db.query(Event).delete()
        db.query(ConfigEntry).delete()
        db.query(User).delete()
        db.commit()
    finally:
        db.close()


def get_csrf(client: TestClient, path: str) -> str:
    resp = client.get(path, follow_redirects=True)
    match = CSRF_RE.search(resp.text)
    assert match, f"csrf token not found on {path}"
    return match.group(1)


def login(client: TestClient, username: str):
    r = client.post(
        "/auth/login",
        data={"csrf_token": get_csrf(client, "/auth/login"),
              "username": username, "password": "password123"},
        follow_redirects=False,
    )
    assert r.status_code == 303


def make_user(db, username: str, role: str = "player") -> User:
    user = User(
        username=username,
        email=f"{username}@upsifs.in",
        password_hash=hash_password("password123"),
        role=role,
        is_verified=True,
    )
    db.add(user)
    db.commit()
    return user


def make_challenge(db, author, *, title: str, flag: str, points: int, event_id=None) -> Challenge:
    challenge = Challenge(
        title=title,
        category="web",
        description="Test challenge.",
        points=points,
        author_id=author.id,
        event_id=event_id,
        flag_template="",
        flag_sha256=sha256_hex(flag),
        hints=[],
        is_published=True,
    )
    db.add(challenge)
    db.commit()
    return challenge


def submit(client: TestClient, cid: int, flag: str, csrf_path: str | None = None):
    return client.post(
        f"/submit/{cid}",
        data={"csrf_token": get_csrf(client, csrf_path or f"/challenges/{cid}"), "flag": flag},
        follow_redirects=False,
    )


def scoreboard_row(client: TestClient, username: str, path: str = "/scoreboard"):
    html = client.get(path).text
    m = re.search(re.escape(username) + r"</td>\s*<td>(\d+)</td>\s*<td>(\d+)</td>", html)
    return (int(m.group(1)), int(m.group(2))) if m else None


def test_archive_current_preserves_data_and_shows_announcing_soon():
    db = SessionLocal()
    try:
        admin = make_user(db, "eventadmin", role="admin")
        make_user(db, "eventplayer")
        old = make_challenge(db, admin, title="Old Week Challenge", flag=OLD_FLAG, points=100)
        old_id = old.id
    finally:
        db.close()

    player = TestClient(app)
    login(player, "eventplayer")
    assert submit(player, old_id, OLD_FLAG).headers["location"].endswith("result=correct")

    admin_client = TestClient(app)
    login(admin_client, "eventadmin")
    r = admin_client.post(
        "/admin/events/archive-current",
        data={"csrf_token": get_csrf(admin_client, "/admin/events"), "name": "Event 1"},
        follow_redirects=False,
    )
    assert r.status_code == 303

    db = SessionLocal()
    try:
        event = db.query(Event).filter(Event.name == "Event 1").one()
        challenge = db.get(Challenge, old_id)
        assert challenge.event_id == event.id
        assert db.query(Solve).count() == 1
        submissions_before = db.query(Submission).count()
        event_id = event.id
    finally:
        db.close()

    board = player.get("/challenges").text
    assert "Next CTF Week — Announcing Soon" in board
    assert "Old Week Challenge" not in board
    admin_board = admin_client.get("/challenges").text
    assert "Next CTF Week — Announcing Soon" in admin_board
    assert "Old Week Challenge" not in admin_board
    assert "Next CTF Week — Announcing Soon" in player.get("/scoreboard").text

    direct = player.get(f"/challenges/{old_id}", follow_redirects=False)
    assert direct.status_code == 303
    assert direct.headers["location"] == f"/events/{event_id}/challenges/{old_id}"

    archive = player.get(f"/events/{event_id}").text
    assert "Old Week Challenge" in archive
    assert f'href="/events/{event_id}/challenges/{old_id}"' in archive
    assert "eventplayer" in archive
    assert scoreboard_row(player, "eventplayer", f"/events/{event_id}") == (100, 1)

    archived_detail = player.get(f"/events/{event_id}/challenges/{old_id}").text
    assert "Old Week Challenge" in archived_detail
    assert "Test challenge." in archived_detail
    assert "Submit flag" not in archived_detail

    # Archived challenges are read-only: no new submission is logged.
    r = submit(player, old_id, OLD_FLAG, csrf_path="/challenges")
    assert r.headers["location"].endswith("result=ended")
    db = SessionLocal()
    try:
        assert db.query(Submission).count() == submissions_before
    finally:
        db.close()


def test_new_event_starts_with_fresh_leaderboard():
    db = SessionLocal()
    try:
        admin = make_user(db, "freshadmin", role="admin")
        make_user(db, "freshplayer")
        old = make_challenge(db, admin, title="Archived Challenge", flag=OLD_FLAG, points=100)
        old_id = old.id
    finally:
        db.close()

    player = TestClient(app)
    login(player, "freshplayer")
    assert submit(player, old_id, OLD_FLAG).headers["location"].endswith("result=correct")

    admin_client = TestClient(app)
    login(admin_client, "freshadmin")
    admin_client.post(
        "/admin/events/archive-current",
        data={"csrf_token": get_csrf(admin_client, "/admin/events"), "name": "Event 1"},
        follow_redirects=False,
    )
    admin_client.post(
        "/admin/events/create",
        data={"csrf_token": get_csrf(admin_client, "/admin/events"), "name": "Event 2"},
        follow_redirects=False,
    )

    db = SessionLocal()
    try:
        event1 = db.query(Event).filter(Event.name == "Event 1").one()
        event2 = db.query(Event).filter(Event.name == "Event 2").one()
        admin = db.query(User).filter(User.username == "freshadmin").one()
        new = make_challenge(db, admin, title="Fresh Challenge", flag=NEW_FLAG, points=50, event_id=event2.id)
        new_id = new.id
        event1_id, event2_id = event1.id, event2.id
    finally:
        db.close()

    admin_client.post(
        f"/admin/events/{event2_id}/start",
        data={"csrf_token": get_csrf(admin_client, "/admin/events")},
        follow_redirects=False,
    )

    board = player.get("/challenges").text
    assert "Fresh Challenge" in board
    assert "Archived Challenge" not in board
    admin_board = admin_client.get("/challenges").text
    assert "Fresh Challenge" in admin_board
    assert "Archived Challenge" not in admin_board
    assert scoreboard_row(player, "freshplayer") == (0, 0)

    submission_rate_limiter.reset_all()
    assert submit(player, new_id, NEW_FLAG).headers["location"].endswith("result=correct")
    assert scoreboard_row(player, "freshplayer") == (50, 1)
    assert scoreboard_row(player, "freshplayer", f"/events/{event1_id}") == (100, 1)
