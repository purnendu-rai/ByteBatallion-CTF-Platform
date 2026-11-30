"""Database models — exactly the tables from the master brief, Section 5.

RULE: flags are NEVER stored in plaintext. `instances` and `submissions`
hold SHA-256 hashes only.
"""

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database import Base, SessionLocal
from app.timeutil import IST


def utc_now() -> datetime:
    """Timezone-aware UTC timestamp used by every created/solved column."""
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    # player | author | admin (only an admin can change roles — Phase 1)
    role: Mapped[str] = mapped_column(String(16), default="player")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False)
    # Email verification — v3.5. New registrations start unverified and
    # cannot log in until they click the verification link. Accounts that
    # existed before v3.5 are grandfathered verified by the migration in
    # database._add_missing_columns (DEFAULT 1 on the ALTER), and the
    # admin bootstrap creates verified admins; the ORM default below
    # (False) is what new signups get.
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)


class UserSession(Base):
    """One server-side login session (v3.6 — fixes the shared-browser
    auto-login bug).

    The old design was a stateless signed cookie holding just `{"uid": n}`:
    it stayed valid for 7 days no matter what — logout only deleted the
    cookie in THAT browser, a password change / ban / admin reset did not
    kill it, and on a shared computer the last user stayed logged in for
    anyone who opened the site next. Sessions are now rows in the DB:

    - the cookie holds only a random opaque token (no user id inside,
      nothing to decode or forge — `secrets.token_urlsafe(32)`);
    - only the SHA-256 of the token is stored, so a DB leak alone does
      not yield usable session cookies;
    - logout, password change, ban and admin password reset REVOKE the
      row, so a replayed / leftover cookie is dead immediately;
    - logging in as a different user from the same browser revokes the
      session that browser was presenting, so the previous user can
      never "come back" on the next visit;
    - rows live in Turso with everything else, so sessions still survive
      a server restart / Render sleep — only a real logout kills them.
    """

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    # SHA-256 hex of the opaque token in the cookie — never the token itself.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Throttled activity stamp (updated at most once per 5 minutes).
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Context only — shown nowhere to other users, never used to reject
    # a request (IPs change on mobile / behind Render's proxy).
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)


# Fixed category list (brief, Section 5)
CHALLENGE_CATEGORIES = ["web", "crypto", "forensics", "pwn", "rev", "osint", "misc"]


class Event(Base):
    """One CTF week/season.

    Challenges belong to an event through `Challenge.event_id`. Solves,
    submissions, hint unlocks and files stay attached to their challenge,
    so archiving an event preserves the full history without copying or
    deleting player data. A fresh event therefore starts with a fresh
    leaderboard simply because scoreboard queries filter by event.
    """

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    # draft | scheduled | live | archived
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EventWave(Base):
    """One release wave inside an event.

    Challenges assigned to a wave stay hidden from the live board until
    the wave is released, either by the admin's "Live now" button
    (`released_at`) or automatically when `scheduled_release_at` passes.
    Released challenges still appear under their normal category on the
    board — waves are an admin release control, not a board section.
    """

    __tablename__ = "event_waves"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    number: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(80), default="Wave 1")
    scheduled_release_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Challenge(Base):
    __tablename__ = "challenges"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    # web | crypto | forensics | pwn | rev | osint | misc
    category: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(Text, default="")
    points: Mapped[int] = mapped_column(Integer, default=100)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Event/season this challenge belongs to. NULL means legacy data from
    # before the event system; the admin archive action assigns those rows
    # to Event 1 without deleting or rewriting solves/submissions.
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("events.id"), nullable=True, index=True
    )
    # Release wave inside the event. NULL means the challenge is not in a
    # wave and appears as soon as its event is live and it is published.
    wave_id: Mapped[int | None] = mapped_column(
        ForeignKey("event_waves.id"), nullable=True, index=True
    )
    # e.g. `BB{web_sqli_{RAND:12}}` — validated in Phase 3 (flag engine).
    flag_template: Mapped[str] = mapped_column(String(255), default="")
    # SHA-256 of the SINGLE challenge flag the admin sets when creating the
    # challenge. Users must submit exactly this flag to solve (simple mode).
    # Plaintext is never stored — only this hash.
    flag_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    files_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hints: Mapped[list] = mapped_column(JSON, default=list)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    # Soft delete (Phase 2): deleted challenges keep their solves in the DB.
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    # Max wrong-flag attempts per player (None = unlimited, the
    # default). The admin picks it in the challenge form: Unlimited or
    # 1–20. At 0 remaining the challenge locks for that player.
    max_attempts: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Instance(Base):
    """One generated per-user flag. Exactly one ACTIVE row per
    (user, challenge) — enforced in application logic (Phase 3).

    The plaintext flag exists only inside the player's generated files;
    the database stores its SHA-256 hash and nothing else.
    """

    __tablename__ = "instances"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    challenge_id: Mapped[int] = mapped_column(ForeignKey("challenges.id"), index=True)
    flag_sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Submission(Base):
    """Every attempt is logged, right or wrong (hash only, never plaintext)."""

    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    challenge_id: Mapped[int] = mapped_column(ForeignKey("challenges.id"), index=True)
    submitted_flag_hash: Mapped[str] = mapped_column(String(64))
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Solve(Base):
    """One row per (user, challenge) — a second correct submit awards nothing.

    `is_rejected` is the admin's cheating call: a rejected solve scores
    NOTHING anywhere (scoreboard, board counts, first blood, profile)
    and locks the challenge for that player — they cannot submit it
    again. Recovering flips it back and restores the points, because
    `points_awarded` is never overwritten by a rejection.
    """

    __tablename__ = "solves"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    challenge_id: Mapped[int] = mapped_column(ForeignKey("challenges.id"), primary_key=True)
    solved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    points_awarded: Mapped[int] = mapped_column(Integer)
    is_rejected: Mapped[bool] = mapped_column(Boolean, default=False)


class Announcement(Base):
    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))


class ConfigEntry(Base):
    """Key/value platform config: name, start/end time, registration_open,
    scoreboard_visible (Phase 5 admin config page)."""

    __tablename__ = "config"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255))


# --- Phase 6:Teams (config toggle `teams_mode`) -------------------------------


class Team(Base):
    """A team of at most TEAM_MAX members (captain included).

    Solves stay per-user; the team scoreboard aggregates them. Nothing
    here ever modifies solo data — toggling teams mode off just runs the
    platform solo again.
    """

    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    captain_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Join/shareable code — generated with `secrets`, never `random`.
    invite_code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class TeamMembership(Base):
    """One row per (team, user) — a player is in at most one team."""

    __tablename__ = "team_members"

    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class HintUnlock(Base):
    """A paid hint was VIEWED by this player (Phase 6).

    Paid hints charge points exactly once — on first view, which is this
    row. `points_charged` is capped at the player's current total so a
    score can never go below 0 (brief §12). Solo scoreboard/profile sums
    solve points MINUS every unlock charge for that user.
    """

    __tablename__ = "hint_unlocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    challenge_id: Mapped[int] = mapped_column(ForeignKey("challenges.id"), index=True)
    # Position of the hint inside the challenge's hint list.
    hint_index: Mapped[int] = mapped_column(Integer)
    points_charged: Mapped[int] = mapped_column(Integer, default=0)
    unlocked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Page(Base):
    """Custom static pages (rules, FAQ, contact) — Phase 6.

    Published pages appear as nav links on every page; the slug is the
    URL part (/pages/<slug>)."""

    __tablename__ = "pages"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    content: Mapped[str] = mapped_column(Text, default="")
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class CheatLog(Base):
    """Written when a player submits a flag that belongs to ANOTHER user.

    The offending player is only ever told "Incorrect" — never that it was
    someone else's flag. This table is admin-only (Phase 5 UI).
    """

    __tablename__ = "cheat_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    challenge_id: Mapped[int] = mapped_column(ForeignKey("challenges.id"), index=True)
    submitted_flag_hash: Mapped[str] = mapped_column(String(64))
    flag_owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    source_ip: Mapped[str] = mapped_column(String(64))
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


# --- platform config helpers (Phase 5) ---------------------------------------


# Phase 6: a team has at most 4 members (captain included).
TEAM_MAX = 4


def get_config(db: Session, key: str, default: str = "") -> str:
    row = db.get(ConfigEntry, key)
    return row.value if row is not None else default


def set_config(db: Session, key: str, value: str) -> None:
    row = db.get(ConfigEntry, key)
    if row is None:
        db.add(ConfigEntry(key=key, value=value))
    else:
        row.value = value
    db.commit()


def events_exist(db: Session) -> bool:
    return db.query(Event.id).first() is not None


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def event_is_live_now(event: Event | None, now: datetime | None = None) -> bool:
    """Whether an event is effectively live at `now`.

    A manually started event is live until archived or its end time
    passes. A scheduled event becomes live automatically at its start
    time and stops being live at its end time.
    """
    if event is None or event.status == "archived":
        return False
    now = now or datetime.now(timezone.utc)
    starts = _aware(event.starts_at)
    ends = _aware(event.ends_at)
    if ends is not None and now >= ends:
        return False
    if event.status == "live":
        return True
    if event.status == "scheduled" and starts is not None and now >= starts:
        return True
    return False


def active_event(db: Session) -> Event | None:
    """The currently live event, if the event system has been started."""
    raw = get_config(db, "active_event_id", "")
    if raw.isdigit():
        event = db.get(Event, int(raw))
        if event_is_live_now(event):
            return event
    candidates = (
        db.query(Event)
        .filter(Event.status.in_(["live", "scheduled"]))
        .order_by(Event.id.desc())
        .all()
    )
    for event in candidates:
        if event_is_live_now(event):
            return event
    return None


def wave_is_released(wave: EventWave | None, now: datetime | None = None) -> bool:
    """A wave is released manually or when its scheduled time arrives."""
    if wave is None:
        return True
    if wave.released_at is not None:
        return True
    scheduled = _aware(wave.scheduled_release_at)
    return scheduled is not None and scheduled <= (now or datetime.now(timezone.utc))


def released_wave_ids(db: Session, event_id: int) -> list[int]:
    return [
        wave.id
        for wave in db.query(EventWave).filter(EventWave.event_id == event_id).all()
        if wave_is_released(wave)
    ]


def challenge_wave_released(db: Session, challenge: Challenge) -> bool:
    if challenge.wave_id is None:
        return True
    wave = db.get(EventWave, challenge.wave_id)
    return wave is not None and wave.event_id == challenge.event_id and wave_is_released(wave)


def announcing_soon(db: Session) -> bool:
    """True once events exist but none is live.

    Before any event is created the platform keeps its legacy behaviour,
    so existing installs/tests do not suddenly hide every challenge.
    """
    return events_exist(db) and active_event(db) is None


def default_challenge_event_id(db: Session) -> int | None:
    """Event new admin-created challenges should belong to.

    Prefer the live event; otherwise use the newest draft so an admin can
    prepare the next CTF week before starting it. Legacy installs with no
    events keep NULL.
    """
    event = active_event(db)
    if event is not None:
        return event.id
    draft = (
        db.query(Event)
        .filter(Event.status.in_(["draft", "scheduled"]))
        .order_by(Event.id.desc())
        .first()
    )
    return draft.id if draft is not None else None


def _parse_config_dt(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        # datetime-local inputs are naive — the admin enters IST times.
        dt = dt.replace(tzinfo=IST)
    return dt


def ctf_state(db: Session) -> dict:
    """Parsed platform config + the current CTF phase (before/running/ended)."""
    start = _parse_config_dt(get_config(db, "ctf_start_time"))
    end = _parse_config_dt(get_config(db, "ctf_end_time"))
    now = datetime.now(timezone.utc)
    phase = "running"
    if start is not None and now < start:
        phase = "before"
    elif end is not None and now > end:
        phase = "ended"
    return {
        "name": get_config(db, "platform_name", "BYTE_BATALLION_CTF_PLATFORM") or "BYTE_BATALLION_CTF_PLATFORM",
        "start": start,
        "end": end,
        "phase": phase,
        "active_event_id": active_event(db).id if active_event(db) else None,
        "announcing_soon": announcing_soon(db),
        "registration_open": get_config(db, "registration_open", "true") == "true",
        "scoreboard_visible": get_config(db, "scoreboard_visible", "true") == "true",
        # Phase 6: when OFF the platform runs solo only; turning it on
        # reveals team mode (pages hidden until then) but NEVER changes
        # any solo solve/score data.
        "teams_mode": get_config(db, "teams_mode", "false") == "true",
    }


# --- hint helpers (Phase 6) ---------------------------------------------------
#
# A challenge stores its hints as a JSON list. Phase 6 adds per-hint
# point costs, so entries are dicts {"text": ..., "cost": ...}. Older
# phase-2 challenges may still hold plain strings — those are FREE hints
# (cost 0). Normalise at every read site so both shapes work forever.


def normalized_hints(raw) -> list[dict]:
    """The challenge's hints as [{"index": i, "text": ..., "cost": ...}].
    `index` is the position in the ORIGINAL list (used as the unlock key)."""
    out: list[dict] = []
    for i, hint in enumerate(raw or []):
        if isinstance(hint, dict):
            text = str(hint.get("text") or "").strip()
            try:
                cost = int(hint.get("cost", 0))
            except (TypeError, ValueError):
                cost = 0
        else:  # legacy plain-string hint from Phase 2 — free
            text = str(hint).strip()
            cost = 0
        if text:
            out.append({"index": i, "text": text, "cost": max(0, min(cost, 100000))})
    return out


def load_public_config() -> dict:
    """Per-request config snapshot for templates (called by middleware)."""
    db = SessionLocal()
    try:
        return ctf_state(db)
    finally:
        db.close()
