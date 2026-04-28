from __future__ import annotations
"""分类相关 Pydantic Schema"""
from datetime import datetime
from pydantic import BaseModel, Field


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    is_public: bool = False
    department: list[str] | None = Field(default_factory=list)
    sort_order: int = 0


class CategoryUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=128)
    description: str | None = None
    is_public: bool | None = None
    department: list[str] | None = None
    sort_order: int | None = None


class CategoryOut(BaseModel):
    id: int
    name: str
    description: str | None
    is_public: bool
    department: list[str]
    sort_order: int
    created_at: datetime
    knowledge_base_count: int = 0

    model_config = {"from_attributes": True}


class PermissionOut(BaseModel):
    user_id: int
    user_name: str
    user_email: str
    category_id: int
    category_name: str
    can_read: bool
    can_write: bool
    can_delete: bool
    can_manage: bool
