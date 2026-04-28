from __future__ import annotations
from pydantic import BaseModel, ConfigDict
from datetime import datetime


class DataSourceCreate(BaseModel):
    name: str
    db_type: str                    # mysql | postgresql | sqlite
    host: str | None = None
    port: int | None = None
    database_name: str | None = None
    username: str | None = None
    password: str | None = None
    query_or_table: str | None = None
    kb_id: int | None = None


class DataSourceUpdate(BaseModel):
    name: str | None = None
    query_or_table: str | None = None
    kb_id: int | None = None
    password: str | None = None     # 可单独更新密码


class DataSourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    db_type: str
    host: str | None
    port: int | None
    database_name: str | None
    username: str | None
    query_or_table: str | None
    kb_id: int | None
    last_sync_at: datetime | None
    sync_status: str
    sync_error: str | None
    row_count: int
    created_at: datetime


class SyncResult(BaseModel):
    success: bool
    rows_synced: int
    message: str
