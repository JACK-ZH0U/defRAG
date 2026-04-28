from __future__ import annotations
"""
认证与授权模块
提供：
  - 当前用户提取（FastAPI Depends）
  - 角色校验装饰器 / 依赖函数
  - 分类级别权限校验
"""
from functools import wraps
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError
from sqlalchemy.orm import Session
from app.core.security import decode_access_token
from app.database import get_db
from app.models.user import User, UserRole
from app.models.permission import CategoryPermission
from app.models.category import Category

bearer_scheme = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# 基础：从 JWT 提取当前用户
# ---------------------------------------------------------------------------

def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    FastAPI 依赖：从 Authorization Bearer Token 中提取并返回当前用户。
    Token 无效或用户不存在时抛出 401。
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="无效的认证凭据",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise credentials_exception
    try:
        payload = decode_access_token(credentials.credentials)
        user_id: str | None = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = db.get(User, int(user_id))
    if user is None or not user.is_active:
        raise credentials_exception
    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """确保当前用户处于激活状态"""
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="用户账号已停用")
    return current_user


# ---------------------------------------------------------------------------
# 角色校验依赖工厂
# ---------------------------------------------------------------------------

def require_roles(*roles: UserRole):
    """
    工厂函数：返回一个 FastAPI 依赖，要求当前用户的角色在 roles 中。
    超级管理员始终通过。

    用法：
        @router.delete("/...", dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN))])
    """
    def dependency(current_user: User = Depends(get_current_active_user)) -> User:
        if current_user.role == UserRole.SUPER_ADMIN:
            return current_user
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"权限不足，需要角色：{[r.value for r in roles]}",
            )
        return current_user
    return dependency


# 常用角色依赖快捷方式
require_super_admin = require_roles(UserRole.SUPER_ADMIN)
require_admin_or_above = require_roles(UserRole.SUPER_ADMIN, UserRole.CATEGORY_ADMIN)


# ---------------------------------------------------------------------------
# 分类级别权限校验
# ---------------------------------------------------------------------------

def _get_permission(db: Session, user: User, category_id: int) -> CategoryPermission | None:
    """从数据库中查询用户对指定分类的权限记录"""
    return (
        db.query(CategoryPermission)
        .filter_by(user_id=user.id, category_id=category_id)
        .first()
    )


def _has_dept_access(user: User, category: Category) -> bool:
    """检查用户部门是否在分类允许的部门列表中"""
    if not user.department or not category.department:
        return False
    allowed = [d.strip() for d in category.department.split(",") if d.strip()]
    return user.department in allowed


def check_category_read(
    category_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> User:
    """依赖：当前用户必须拥有指定分类的读权限"""
    if current_user.role == UserRole.SUPER_ADMIN:
        return current_user
    cat = db.get(Category, category_id)
    if cat and cat.is_public:
        return current_user
    if cat and _has_dept_access(current_user, cat):
        return current_user
    perm = _get_permission(db, current_user, category_id)
    if perm is None or not perm.can_read:
        raise HTTPException(status_code=403, detail="无该分类的访问权限")
    return current_user


def check_category_write(
    category_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
) -> User:
    """依赖：当前用户必须拥有指定分类的写权限（上传文档）"""
    if current_user.role == UserRole.SUPER_ADMIN:
        return current_user
    perm = _get_permission(db, current_user, category_id)
    if perm is None or not perm.can_write:
        raise HTTPException(status_code=403, detail="无该分类的上传权限")
    return current_user


def has_category_read(user: User, category_id: int, db: Session) -> bool:
    """工具函数（非依赖）：检查用户是否有指定分类读权限"""
    if user.role == UserRole.SUPER_ADMIN:
        return True
    cat = db.get(Category, category_id)
    if cat and cat.is_public:
        return True
    if cat and _has_dept_access(user, cat):
        return True
    perm = _get_permission(db, user, category_id)
    return perm is not None and perm.can_read
