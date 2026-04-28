from __future__ import annotations
"""
审计日志模型
记录所有敏感操作：文档上传/删除、用户管理、问答记录等
"""
from datetime import datetime
from sqlalchemy import String, Text, DateTime, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # 操作分类：document | knowledge_base | category | user | chat
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_id: Mapped[str | None] = mapped_column(String(128))     # 操作对象的 ID
    resource_name: Mapped[str | None] = mapped_column(String(512))   # 操作对象名称（冗余存储）
    detail: Mapped[dict | None] = mapped_column(JSON)                # 额外详情（JSON）
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    # 关联
    user: Mapped["User | None"] = relationship(back_populates="audit_logs")  # noqa: F821

    def __repr__(self) -> str:
        return f"<AuditLog id={self.id} action={self.action} user_id={self.user_id}>"
