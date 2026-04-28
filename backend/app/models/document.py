from __future__ import annotations
"""
文档模型
记录已上传文档的元数据，实际内容以向量形式存储于 ChromaDB
"""
import enum
from datetime import datetime
from sqlalchemy import String, Text, Integer, DateTime, ForeignKey, Enum as SAEnum, BigInteger
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class DocumentStatus(str, enum.Enum):
    PENDING = "pending"         # 已上传，等待处理
    PROCESSING = "processing"   # 解析与向量化中
    READY = "ready"             # 已入库，可检索
    FAILED = "failed"           # 处理失败


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    file_type: Mapped[str] = mapped_column(String(32), nullable=False)   # pdf | docx | xlsx | ...
    file_size: Mapped[int] = mapped_column(BigInteger, default=0)        # 字节数
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False) # 服务器存储路径
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)         # 切片总数
    status: Mapped[DocumentStatus] = mapped_column(
        SAEnum(DocumentStatus), default=DocumentStatus.PENDING
    )
    error_message: Mapped[str | None] = mapped_column(Text)              # 处理失败时的错误信息
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True
    )
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    # 关联
    knowledge_base: Mapped["KnowledgeBase"] = relationship(back_populates="documents")  # noqa: F821
    uploader: Mapped["User | None"] = relationship("User", foreign_keys=[uploaded_by])  # noqa: F821

    def __repr__(self) -> str:
        return f"<Document id={self.id} filename={self.original_filename} status={self.status}>"
