from __future__ import annotations
"""
知识库分类模型
示例分类：公司规章制度、人力资源、简历库、财务部、技术文档等
"""
from datetime import datetime
from sqlalchemy import String, Text, Boolean, DateTime, Integer, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False)  # 公开分类（所有人可见）
    department: Mapped[str | None] = mapped_column(String(512), index=True)  # 逗号分隔的多部门（同部门用户自动有读权限）
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    # 关联
    knowledge_bases: Mapped[list["KnowledgeBase"]] = relationship(  # noqa: F821
        back_populates="category", cascade="all, delete-orphan"
    )
    permissions: Mapped[list["CategoryPermission"]] = relationship(  # noqa: F821
        back_populates="category", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Category id={self.id} name={self.name}>"
