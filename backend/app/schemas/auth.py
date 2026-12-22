from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import UserRole


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)


class TokenUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: TokenUser


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8)
    role: UserRole = UserRole.STAFF
    is_active: bool = True


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8)
    account_type: Literal["staff", "doctor"] = "staff"


class InvitationCreate(BaseModel):
    email: EmailStr
    role: UserRole = UserRole.STAFF
    doctor_id: int | None = None
    expires_hours: int = Field(default=72, ge=1, le=168)


class InvitationRead(BaseModel):
    id: int
    email: EmailStr
    role: UserRole
    doctor_id: int | None
    expires_at: datetime
    used_at: datetime | None
    created_at: datetime
    invite_token: str | None = None


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=20)
    password: str = Field(min_length=8)
    full_name: str | None = Field(default=None, min_length=2, max_length=160)


class UserRead(TokenUser):
    created_at: datetime


class TokenPayload(BaseModel):
    sub: str
    role: UserRole | None = None
