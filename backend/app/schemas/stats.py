from __future__ import annotations
from pydantic import BaseModel


class StatsOverview(BaseModel):
    total_users: int
    total_categories: int
    total_kbs: int
    total_documents: int
    total_chunks: int
    total_queries: int
    docs_ready: int
    docs_processing: int
    docs_failed: int


class DailyQueryCount(BaseModel):
    date: str       # "YYYY-MM-DD"
    count: int


class TopQuery(BaseModel):
    query: str
    count: int


class KBUsage(BaseModel):
    kb_id: int
    kb_name: str
    query_count: int
