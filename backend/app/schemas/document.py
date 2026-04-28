from __future__ import annotations
"""文档相关 Pydantic Schema"""
from datetime import datetime
from pydantic import BaseModel
from app.models.document import DocumentStatus


class DocumentOut(BaseModel):
    id: int
    original_filename: str
    file_type: str
    file_size: int
    chunk_count: int
    status: DocumentStatus
    error_message: str | None
    knowledge_base_id: int
    uploaded_by: int | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentChunkOut(BaseModel):
    """检索到的文档片段"""
    document_id: int
    original_filename: str
    chunk_index: int
    content: str
    score: float  # 相似度分数（越高越相关）
