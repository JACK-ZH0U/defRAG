from __future__ import annotations
"""
用户-分类权限关联表
实现 RBAC 权限粒度到"分类"级别，可扩展到具体知识库
"""
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Boolean, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class CategoryPermission(Base):
    """用户对某分类的访问权限"""
    __tablename__ = "category_permissions"
    __table_args__ = (
        UniqueConstraint("user_id", "category_id", name="uq_user_category"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), index=True
    )
    can_read: Mapped[bool] = mapped_column(Boolean, default=True)    # 问答检索
    can_write: Mapped[bool] = mapped_column(Boolean, default=False)  # 上传文档
    can_delete: Mapped[bool] = mapped_column(Boolean, default=False) # 删除文档
    can_manage: Mapped[bool] = mapped_column(Boolean, default=False) # 管理知识库（增删）
    granted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    granted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    # 关联
    user: Mapped["User"] = relationship(  # noqa: F821
        "User", foreign_keys=[user_id], back_populates="category_permissions"
    )
    category: Mapped["Category"] = relationship(  # noqa: F821
        "Category", back_populates="permissions"
    )

    def __repr__(self) -> str:
        return (
            f"<CategoryPermission user={self.user_id} category={self.category_id} "
            f"read={self.can_read} write={self.can_write}>"
        )
