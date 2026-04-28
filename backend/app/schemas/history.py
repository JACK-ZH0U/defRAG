from __future__ import annotations
from pydantic import BaseModel, ConfigDict
from datetime import datetime
from typing import Any


class SessionCreate(BaseModel):
    title: str | None = None
    kb_ids: list[int] = []


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str | None
    kb_ids: str          # JSON string，前端自行解析
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    session_id: int
    role: str
    content: str
    sources: str         # JSON string
    mode: str
    created_at: datetime


class SessionDetail(SessionOut):
    messages: list[MessageOut] = []
