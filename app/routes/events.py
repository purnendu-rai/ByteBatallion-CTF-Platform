"""Public event archive views.

Archived CTF weeks stay viewable forever: challenges, solves,
submissions and the final leaderboard are read from the original rows,
filtered by the event that owns each challenge. Nothing is copied or
deleted when an event is archived.
"""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.flag_engine import list_original_files
from app.models import Challenge, Event, Solve, Submission, User, active_event, challenge_wave_released, event_is_live_now
from app.routes.scoreboard import ranked_players
from app.security import require_user
from app.storage import get_storage

router = APIRouter(prefix="/events", tags=["events"])
from app.timeutil import format_ist
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))
templates.env.filters["ist"] = format_ist


def _event_counts(db: Session, event_id: int) -> dict:
    return {
        "challenges": db.query(func.count()).select_from(Challenge)
        .filter(Challenge.event_id == event_id, Challenge.is_deleted.is_(False)).scalar() or 0,
        "solves": db.query(func.count()).select_from(Solve)
        .join(Challenge, Challenge.id == Solve.challenge_id)
        .filter(Challenge.event_id == event_id, Solve.is_rejected.is_(False)).scalar() or 0,
        "submissions": db.query(func.count()).select_from(Submission)
        .join(Challenge, Challenge.id == Submission.challenge_id)
        .filter(Challenge.event_id == event_id).scalar() or 0,
    }


@router.get("")
def events_list(
    request: Request,
    user=Depends(require_user),
    db: Session = Depends(get_db),
):
    events = db.query(Event).order_by(Event.id.desc()).all()
    if user.role != "admin":
        events = [e for e in events if e.status == "archived" or event_is_live_now(e)]
    rows = [{"event": event, **_event_counts(db, event.id)} for event in events]
    return templates.TemplateResponse(
        request=request,
        name="events/list.html",
        context={"rows": rows, "active_event": active_event(db)},
    )


@router.get("/{event_id}")
def event_detail(
    event_id: int,
    request: Request,
    user=Depends(require_user),
    db: Session = Depends(get_db),
):
    event = db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404)
    if event.status in ("draft", "scheduled") and not event_is_live_now(event) and user.role != "admin":
        raise HTTPException(status_code=404)

    challenge_rows = (
        db.query(Challenge, func.count(User.id))
        .outerjoin(Solve, (Solve.challenge_id == Challenge.id) & (Solve.is_rejected.is_(False)))
        .outerjoin(User, (User.id == Solve.user_id) & (User.is_banned.is_(False)))
        .filter(Challenge.event_id == event.id, Challenge.is_deleted.is_(False))
        .order_by(Challenge.created_at, Challenge.id)
        .group_by(Challenge.id)
        .all()
    )
    challenges = [
        {"challenge": challenge, "solves": solve_count}
        for challenge, solve_count in challenge_rows
        if (challenge.is_published or user.role == "admin")
        and (event.status == "archived" or user.role == "admin" or challenge_wave_released(db, challenge))
    ]
    recent_solves = (
        db.query(Solve, User.username, Challenge.title)
        .join(User, User.id == Solve.user_id)
        .join(Challenge, Challenge.id == Solve.challenge_id)
        .filter(Challenge.event_id == event.id, Solve.is_rejected.is_(False), User.is_banned.is_(False))
        .order_by(Solve.solved_at.desc())
        .limit(25)
        .all()
    )
    return templates.TemplateResponse(
        request=request,
        name="events/detail.html",
        context={
            "event": event,
            "counts": _event_counts(db, event.id),
            "challenges": challenges,
            "leaderboard": ranked_players(db, event_id=event.id),
            "recent_solves": recent_solves,
        },
    )


def _get_event_challenge(db: Session, event_id: int, challenge_id: int, user) -> tuple[Event, Challenge]:
    event = db.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404)
    if event.status in ("draft", "scheduled") and not event_is_live_now(event) and user.role != "admin":
        raise HTTPException(status_code=404)
    challenge = db.get(Challenge, challenge_id)
    if (
        challenge is None
        or challenge.is_deleted
        or challenge.event_id != event.id
        or (not challenge.is_published and user.role != "admin")
        or (event.status != "archived" and user.role != "admin" and not challenge_wave_released(db, challenge))
    ):
        raise HTTPException(status_code=404)
    return event, challenge


@router.get("/{event_id}/challenges/{challenge_id}")
def event_challenge_detail(
    event_id: int,
    challenge_id: int,
    request: Request,
    user=Depends(require_user),
    db: Session = Depends(get_db),
):
    event, challenge = _get_event_challenge(db, event_id, challenge_id, user)
    solve_count = (
        db.query(func.count()).select_from(Solve)
        .join(User, User.id == Solve.user_id)
        .filter(
            Solve.challenge_id == challenge.id,
            User.is_banned.is_(False),
            Solve.is_rejected.is_(False),
        )
        .scalar()
    )
    files = list_original_files(challenge.id)
    return templates.TemplateResponse(
        request=request,
        name="events/challenge_detail.html",
        context={
            "event": event,
            "challenge": challenge,
            "solve_count": solve_count,
            "files": files,
            "has_files": bool(files),
        },
    )


@router.get("/{event_id}/challenges/{challenge_id}/download/{filename}")
def event_challenge_download(
    event_id: int,
    challenge_id: int,
    filename: str,
    user=Depends(require_user),
    db: Session = Depends(get_db),
):
    _event, challenge = _get_event_challenge(db, event_id, challenge_id, user)
    return get_storage().download_response(challenge.id, filename)
