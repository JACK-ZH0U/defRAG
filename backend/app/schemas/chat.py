from __future__ import annotations
"""对话相关 Pydantic Schema"""
from pydantic import BaseModel, Field
from app.schemas.document import DocumentChunkOut


class ChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    knowledge_base_ids: list[int] = Field(min_length=1, description="要检索的知识库 ID 列表")
    mode: str = "rag"  # rag | keyword（检索模式）
    top_k: int = Field(default=5, ge=1, le=20)


class ChatResponse(BaseModel):
    query: str
    answer: str
    sources: list[DocumentChunkOut]
    mode: str
    llm_enabled: bool  # 是否使用了 LLM 生成答案
    model_used: str | None = None
