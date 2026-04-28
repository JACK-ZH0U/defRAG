from __future__ import annotations
"""知识库相关 Pydantic Schema"""
from datetime import datetime
from pydantic import BaseModel, Field


class KBCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    category_id: int


class KBUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=128)
    description: str | None = None
    is_active: bool | None = None


class KBOut(BaseModel):
    id: int
    name: str
    description: str | None
    chroma_collection: str
    category_id: int
    is_active: bool
    document_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}
