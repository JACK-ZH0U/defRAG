from __future__ import annotations
"""
认证路由：登录、注册、当前用户信息
"""
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.user import UserCreate, UserOut, Token, LoginRequest
from app.core.security import hash_password, verify_password, create_access_token
from app.core.auth import get_current_active_user, require_super_admin
from app.core.rate_limiter import login_rate_limit, clear_attempts
from app.services.audit_service import log_action

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/login", response_model=Token, summary="用户登录",
             dependencies=[Depends(login_rate_limit)])
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        log_action(
            db, action="login_failed", resource_type="user",
            user_id=None, resource_id=None,
            detail={"email": payload.email},
            ip_address=request.client.host if request.client else None,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="邮箱或密码不正确",
        )
    if not user.is_active:
        raise HTTPException(status_code=400, detail="账号已停用，请联系管理员")

    # 登录成功，清除该 IP 的失败计数
    if request.client:
        clear_attempts(request.client.host)

    token = create_access_token(
        subject=user.id,
        extra={"role": user.role.value, "email": user.email},
    )
    log_action(
        db, action="login", resource_type="user",
        user_id=user.id, resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    return Token(access_token=token, user=UserOut.model_validate(user))


@router.post("/register", response_model=UserOut, status_code=201, summary="注册用户（超级管理员操作）")
def register(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_super_admin),
):
    """仅超级管理员可创建新用户"""
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=409, detail="该邮箱已被注册")
    if payload.employee_id and db.query(User).filter(User.employee_id == payload.employee_id).first():
        raise HTTPException(status_code=409, detail="该工号已被使用")

    user = User(
        email=payload.email,
        employee_id=payload.employee_id,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        department=payload.department,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/me", response_model=UserOut, summary="获取当前用户信息")
def get_me(current_user: User = Depends(get_current_active_user)):
    return UserOut.model_validate(current_user)


@router.get("/me/permissions", summary="获取当前用户的分类权限列表")
def get_my_permissions(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    返回当前用户对各分类的权限。
    super_admin 拥有所有权限，直接返回 is_super_admin=true 由前端处理。
    """
    if current_user.role == UserRole.SUPER_ADMIN:
        return {"is_super_admin": True, "permissions": {}}

    from app.models.permission import CategoryPermission
    from app.models.category import Category

    # 单独授权的权限
    explicit = {
        p.category_id: {
            "can_read":   p.can_read,
            "can_write":  p.can_write,
            "can_delete": p.can_delete,
            "can_manage": p.can_manage,
        }
        for p in db.query(CategoryPermission).filter_by(user_id=current_user.id).all()
    }

    # 部门匹配的分类自动给读权限
    if current_user.department:
        dept_cats = db.query(Category).filter(
            Category.department == current_user.department
        ).all()
        for cat in dept_cats:
            if cat.id not in explicit:
                explicit[cat.id] = {
                    "can_read": True, "can_write": False,
                    "can_delete": False, "can_manage": False,
                }

    return {"is_super_admin": False, "permissions": explicit}
