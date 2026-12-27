import hashlib
import secrets
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock
from time import monotonic

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash, verify_password
from app.db.base import utcnow
from app.db.session import get_db
from app.models.doctor import Doctor
from app.models.enums import UserRole
from app.models.invitation import Invitation
from app.models.user import User
from app.schemas.auth import (
    AcceptInvitationRequest,
    InvitationCreate,
    InvitationRead,
    LoginRequest,
    TokenResponse,
    TokenUser,
    UserCreate,
    UserRead,
)
from app.services.audit_service import write_audit_log

router = APIRouter()
_AUTH_RATE_WINDOW_SECONDS = 60
_AUTH_RATE_MAX_REQUESTS = 10
_AUTH_RATE_MAX_KEYS = 10_000
_auth_limits: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
_auth_limits_lock = Lock()


def _reset_auth_rate_limits() -> None:
    with _auth_limits_lock:
        _auth_limits.clear()


def _enforce_auth_rate_limit(scope: str, request: Request) -> None:
    # Existing regression tests perform many sequential logins from TestClient;
    # test_release.py exercises enforcement explicitly by overriding environment.
    if settings.environment == "test":
        return
    client_ip = request.client.host if request.client and request.client.host else "unknown"
    key = (scope, client_ip)
    now = monotonic()
    with _auth_limits_lock:
        queue = _auth_limits.get(key)
        if queue is None:
            queue = deque()
            _auth_limits[key] = queue
        _auth_limits.move_to_end(key)
        while len(_auth_limits) > _AUTH_RATE_MAX_KEYS:
            _auth_limits.popitem(last=False)
        while queue and queue[0] <= now - _AUTH_RATE_WINDOW_SECONDS:
            queue.popleft()
        if len(queue) >= _AUTH_RATE_MAX_REQUESTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please wait a minute and try again.",
                headers={"Retry-After": str(_AUTH_RATE_WINDOW_SECONDS)},
            )
        queue.append(now)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    _enforce_auth_rate_limit("login", request)
    user = db.query(User).filter(User.email == payload.email).one_or_none()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive.")

    token = create_access_token(user.id, {"role": user.role.value})
    write_audit_log(
        db,
        actor=user,
        action="auth.login",
        entity_type="User",
        entity_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.access_token_expire_minutes,
        user=TokenUser.model_validate(user),
    )


@router.post("/register")
def register() -> None:
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Public registration is disabled. Use an invitation from a hospital administrator.",
    )


@router.post("/invitations", response_model=InvitationRead, status_code=status.HTTP_201_CREATED)
def create_invitation(
    payload: InvitationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    if current_user.role != UserRole.SUPER_ADMIN and payload.role in {UserRole.SUPER_ADMIN, UserRole.ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only super admins can invite admin or super admin accounts.",
        )
    if db.query(User).filter(User.email == payload.email).one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists.")
    pending_rows = (
        db.query(Invitation)
        .filter(Invitation.email == payload.email, Invitation.used_at.is_(None))
        .all()
    )
    pending = next((row for row in pending_rows if _as_utc(row.expires_at) > utcnow()), None)
    if pending:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An active invitation already exists for this email.")

    doctor: Doctor | None = None
    if payload.role == UserRole.DOCTOR:
        if payload.doctor_id is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="doctor_id is required for doctor invitations.")
        doctor = db.query(Doctor).filter(Doctor.id == payload.doctor_id).one_or_none()
        if not doctor:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found.")
        if not doctor.is_active:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Inactive doctors cannot be invited.")
        if doctor.email.lower() != payload.email.lower():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invitation email must match the doctor profile email.",
            )
        if doctor.user_id is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Doctor already has a linked user account.")
        existing_link = (
            db.query(Invitation)
            .filter(Invitation.doctor_id == doctor.id, Invitation.used_at.is_(None))
            .one_or_none()
        )
        if existing_link:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Doctor already has a pending invitation.")
    elif payload.doctor_id is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="doctor_id can only be set for doctor invitations.",
        )

    raw_token = secrets.token_urlsafe(32)
    invitation = Invitation(
        email=payload.email,
        role=payload.role,
        doctor_id=doctor.id if doctor else None,
        token_hash=_hash_token(raw_token),
        expires_at=utcnow() + timedelta(hours=payload.expires_hours),
        created_by_id=current_user.id,
    )
    db.add(invitation)
    db.flush()
    write_audit_log(
        db,
        actor=current_user,
        action="auth.invite",
        entity_type="Invitation",
        entity_id=invitation.id,
        metadata={"email": invitation.email, "role": invitation.role.value, "expires_at": invitation.expires_at.isoformat()},
    )
    db.commit()
    db.refresh(invitation)
    return {
        "id": invitation.id,
        "email": invitation.email,
        "role": invitation.role,
        "doctor_id": invitation.doctor_id,
        "expires_at": invitation.expires_at,
        "used_at": invitation.used_at,
        "created_at": invitation.created_at,
        "invite_token": raw_token,
    }


@router.post("/accept-invitation", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def accept_invitation(
    payload: AcceptInvitationRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    _enforce_auth_rate_limit("accept_invitation", request)
    invitation = (
        db.query(Invitation)
        .filter(Invitation.token_hash == _hash_token(payload.token))
        .with_for_update()
        .one_or_none()
    )
    if not invitation or invitation.used_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation is invalid or has already been used.")
    if _as_utc(invitation.expires_at) <= utcnow():
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invitation has expired. Ask an administrator for a new one.")
    if db.query(User).filter(User.email == invitation.email).one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists.")

    doctor: Doctor | None = None
    if invitation.role == UserRole.DOCTOR:
        doctor = db.query(Doctor).filter(Doctor.id == invitation.doctor_id).one_or_none()
        if not doctor or not doctor.is_active or doctor.user_id is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Doctor profile is unavailable for linking.")
        full_name = doctor.name
    else:
        full_name = payload.full_name or invitation.email.split("@")[0]

    user = User(
        email=invitation.email,
        full_name=full_name,
        hashed_password=get_password_hash(payload.password),
        role=invitation.role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    if doctor:
        doctor.user_id = user.id
    invitation.used_at = utcnow()
    write_audit_log(
        db,
        actor=user,
        action="auth.accept_invitation",
        entity_type="Invitation",
        entity_id=invitation.id,
        metadata={"role": user.role.value},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, {"role": user.role.value})
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.access_token_expire_minutes,
        user=TokenUser.model_validate(user),
    )


@router.get("/invitations", response_model=list[InvitationRead])
def list_invitations(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> list[dict]:
    rows = db.query(Invitation).order_by(Invitation.created_at.desc()).limit(100).all()
    return [
        {
            "id": row.id,
            "email": row.email,
            "role": row.role,
            "doctor_id": row.doctor_id,
            "expires_at": row.expires_at,
            "used_at": row.used_at,
            "created_at": row.created_at,
            "invite_token": None,
        }
        for row in rows
    ]


@router.get("/me", response_model=UserRead)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> User:
    if payload.role in {UserRole.SUPER_ADMIN, UserRole.ADMIN} and current_user.role != UserRole.SUPER_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only super admins can create admin or super admin accounts.",
        )
    existing = db.query(User).filter(User.email == payload.email).one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists.")
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=get_password_hash(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)
    db.flush()
    write_audit_log(db, actor=current_user, action="user.create", entity_type="User", entity_id=user.id)
    db.commit()
    db.refresh(user)
    return user
