from __future__ import annotations
"""用户相关 Pydantic Schema"""
from datetime import datetime
from typing import Annotated
from pydantic import BaseModel, Field, AfterValidator
from app.models.user import UserRole


def _validate_email(v: str) -> str:
    if "@" not in v or v.startswith("@") or v.endswith("@"):
        raise ValueError("不是有效的邮箱格式")
    return v.lower()


EmailField = Annotated[str, AfterValidator(_validate_email)]


class UserCreate(BaseModel):
    email: EmailField
    employee_id: str | None = None
    full_name: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=6)
    role: UserRole = UserRole.MEMBER
    department: str | None = Field(None, max_length=64)


class UserUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=128)
    role: UserRole | None = None
    is_active: bool | None = None
    password: str | None = Field(None, min_length=6)
    department: str | None = Field(None, max_length=64)


class UserOut(BaseModel):
    id: int
    email: str
    employee_id: str | None
    full_name: str
    role: UserRole
    department: str | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class LoginRequest(BaseModel):
    email: EmailField
    password: str
