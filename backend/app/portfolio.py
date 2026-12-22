"""Disposable, isolated PostgreSQL workspaces for the portfolio deployment only."""

import re
import secrets
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import event, text
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from app.api.deps import oauth2_scheme
from app.api.routes.workforce import today
from app.core.config import settings
from app.core.security import create_access_token, decode_access_token
from app.db.base import Base, utcnow
from app.db.init_db import ensure_initial_data
from app.db.session import engine
from app.models import (
    Department,
    Doctor,
    DutyAssignment,
    LeaveRequest,
    Notification,
    User,
)
from app.models.enums import DutyType, UserRole, LeaveStatus
from app.schemas.auth import TokenResponse, TokenUser
from app.services.roster_scheduler import RosterScheduler
from app.services.analytics_service import refresh_balance_ledgers

router = APIRouter()
SPACE = re.compile(r"visit_[a-f0-9]{32}")
ROLES = {"admin": "Mira Chowdhury", "doctor": "Dr. Nila Sen", "staff": "Rafi Karim"}
LIFETIME = 30


def verify_target(conn):
    if (
        settings.environment != "demo"
        or conn.dialect.name != "postgresql"
        or settings.smtp_host
    ):
        raise RuntimeError("Demo requires dedicated PostgreSQL and disabled SMTP.")
    if not conn.scalar(
        text("""SELECT current_database()='roster_portfolio_demo'
        AND current_user='portfolio' AND current_setting('is_superuser')='off' AND NOT EXISTS (
        SELECT FROM pg_tables WHERE schemaname='public' AND tablename <> 'demo_visits')""")
    ):
        raise RuntimeError("Refusing to start outside the isolated portfolio database.")


def initialize():
    with engine.begin() as conn:
        verify_target(conn)
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS public.demo_visits (space text PRIMARY KEY, expires timestamptz NOT NULL)"
            )
        )


def populate(db):
    ensure_initial_data(db)
    users = {}
    for role, name in ROLES.items():
        users[role] = User(
            full_name=name,
            email=role + "@demo.example.com",
            role=UserRole(role),
            hashed_password="disabled",
        )
        db.add(users[role])
    db.flush()
    departments = db.query(Department).order_by(Department.id).all()
    names = "Rina Das|Ayan Roy|Arif Noor|Farah Islam|Nadia Karim|Hasan Alam|Reza Haque|Tara Saha|Asha Khan|Rumi Ali|Kamal Sen|Nabil Ahmed|Maya Paul|Dina Biswas|Samir Rahman|Lina Akter|Ira Kabir|Pavel Miah".split(
        "|"
    )
    for i, name in enumerate(names):
        db.add(
            Doctor(
                name="Dr. " + name,
                email=f"sample{i}@demo.example.com",
                phone="00000000000",
                department_id=departments[i % len(departments)].id,
                designation="Medical officer",
                max_monthly_duty=16,
                weekly_off_day=[
                    "Sunday",
                    "Monday",
                    "Tuesday",
                    "Wednesday",
                    "Thursday",
                    "Friday",
                    "Saturday",
                ][i % 7],
            )
        )
    db.commit()
    now = today()
    RosterScheduler(db).generate_monthly_roster(
        month=now.month, year=now.year, actor=users["admin"], seed=601
    )
    rows = db.query(DutyAssignment).filter_by(duty_date=now)
    chosen = rows.filter_by(duty_type=DutyType.EMERGENCY_MORNING).one().doctor
    chosen.name = users["doctor"].full_name
    chosen.user_id = users["doctor"].id
    chosen.email = users["doctor"].email
    db.delete(rows.filter_by(duty_type=DutyType.OUTDOOR).one())
    db.flush()
    refresh_balance_ledgers(db, month=now.month, year=now.year)
    db.add(
        LeaveRequest(
            doctor_id=chosen.id, leave_date=now, reason="Training workshop (sample)"
        )
    )
    db.add(
        Notification(
            user_id=chosen.user_id,
            title="Your schedule is ready",
            message="Review today's Emergency Morning duty in My week.",
        )
    )
    db.commit()


def allocate():
    with engine.begin() as conn:
        verify_target(conn)
        conn.execute(text("SELECT pg_advisory_xact_lock(603901)"))
        for old in conn.scalars(
            text(
                "DELETE FROM public.demo_visits WHERE expires <= now() RETURNING space"
            )
        ).all():
            if SPACE.fullmatch(old):
                conn.execute(DropSchema(old, cascade=True, if_exists=True))
        if conn.scalar(text("SELECT count(*) FROM public.demo_visits")) >= 40:
            raise HTTPException(503, "Demo is full. Please try again later.")
        space = "visit_" + secrets.token_hex(16)
        expiry = utcnow() + timedelta(minutes=LIFETIME)
        conn.execute(
            text("INSERT INTO public.demo_visits VALUES (:name,:expiry)"),
            {"name": space, "expiry": expiry},
        )
        conn.execute(CreateSchema(space))
        conn.exec_driver_sql(f'SET LOCAL search_path TO "{space}"')
        Base.metadata.create_all(conn)
        with Session(bind=conn, join_transaction_mode="create_savepoint") as db:
            populate(db)
    return space, int(expiry.timestamp())


def claims(token):
    data = decode_access_token(token) or {}
    if not SPACE.fullmatch(str(data.get("visit", ""))):
        raise HTTPException(401, "Demo expired. Start a new workspace.")
    return data


def scoped_session(space):
    if not SPACE.fullmatch(space):
        raise HTTPException(401, "Invalid workspace.")
    db = Session(engine, autoflush=False, info={"visit": space})

    @event.listens_for(db, "after_begin")
    def scope(session, transaction, connection):
        if not connection.scalar(
            text(
                "SELECT 1 FROM public.demo_visits WHERE space=:space AND expires>now()"
            ),
            {"space": space},
        ):
            raise HTTPException(401, "Demo expired. Start a new workspace.")
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{space}"')

    return db


def visit_db(token: Annotated[str, Depends(oauth2_scheme)]):
    with scoped_session(claims(token)["visit"]) as db:
        yield db


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["admin", "doctor", "staff"]


@router.post("/session", response_model=TokenResponse)
def enter(payload: Entry, request: Request):
    bearer = request.headers.get("authorization")
    if bearer:
        current = claims(bearer.removeprefix("Bearer "))
        space, expiry = current["visit"], current["exp"]
    else:
        space, expiry = allocate()
    with scoped_session(space) as db:
        user = (
            db.query(User)
            .filter_by(
                email=payload.role + "@demo.example.com",
                role=UserRole(payload.role),
                is_active=True,
            )
            .one_or_none()
        )
        if not user:
            raise HTTPException(409, "This sample account is unavailable. Start over.")
        token = create_access_token(
            user.id, {"role": payload.role, "visit": space, "exp": expiry}
        )
        return TokenResponse(
            access_token=token,
            user=TokenUser.model_validate(user),
            expires_in_minutes=max(0, (expiry - int(utcnow().timestamp())) // 60),
        )
