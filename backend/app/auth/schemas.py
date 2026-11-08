"""Auth request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.organizations.models import OrgRole


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=1, max_length=200)

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        checks = [any(c.isdigit() for c in v), any(c.isalpha() for c in v)]
        if not all(checks):
            raise ValueError("password must contain letters and numbers")
        return v


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AuthUserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_verified: bool
    is_super_admin: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    role: OrgRole
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class MeResponse(BaseModel):
    user: AuthUserOut
    memberships: list[MembershipOut]


class VerifyEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=10)


class ResendVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str
    new_password: str = Field(min_length=10, max_length=128)

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if not (any(c.isdigit() for c in v) and any(c.isalpha() for c in v)):
            raise ValueError("password must contain letters and numbers")
        return v
