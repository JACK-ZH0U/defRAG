from __future__ import annotations
"""
分类管理路由：增删改查分类 + 用户权限管理
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import User, UserRole
from app.models.category import Category
from app.models.permission import CategoryPermission
from app.schemas.category import CategoryCreate, CategoryUpdate, CategoryOut, PermissionOut
from app.core.auth import get_current_active_user, require_super_admin
from app.services.audit_service import log_action

router = APIRouter(prefix="/categories", tags=["分类管理"])


def _depts_to_str(depts: list[str] | None) -> str | None:
    """将部门列表序列化为逗号分隔字符串存入数据库"""
    if not depts:
        return None
    cleaned = [d.strip() for d in depts if d.strip()]
    return ",".join(cleaned) if cleaned else None


def _str_to_depts(raw: str | None) -> list[str]:
    """将数据库中逗号分隔字符串反序列化为部门列表"""
    if not raw:
        return []
    return [d.strip() for d in raw.split(",") if d.strip()]


def _to_out(cat: Category, db: Session) -> CategoryOut:
    kb_count = len(cat.knowledge_bases) if cat.knowledge_bases else 0
    return CategoryOut(
        id=cat.id,
        name=cat.name,
        description=cat.description,
        is_public=cat.is_public,
        department=_str_to_depts(cat.department),
        sort_order=cat.sort_order,
        created_at=cat.created_at,
        knowledge_base_count=kb_count,
    )


@router.get("/", response_model=list[CategoryOut], summary="获取分类列表")
def list_categories(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    超级管理员返回全部分类；
    其他用户返回：公开分类 + 已授权分类
    """
    if current_user.role == UserRole.SUPER_ADMIN:
        cats = db.query(Category).order_by(Category.sort_order).all()
    else:
        # 公开分类
        public = db.query(Category).filter(Category.is_public == True).all()  # noqa: E712
        # 同部门分类（用户部门在分类的多部门列表中）
        dept_cats = []
        if current_user.department:
            all_non_public = db.query(Category).filter(Category.is_public == False).all()  # noqa: E712
            dept_cats = [
                c for c in all_non_public
                if current_user.department in _str_to_depts(c.department)
            ]
        # 单独授权的分类
        permitted_ids = {
            p.category_id
            for p in db.query(CategoryPermission)
            .filter(CategoryPermission.user_id == current_user.id, CategoryPermission.can_read == True)  # noqa: E712
            .all()
        }
        granted = db.query(Category).filter(
            Category.id.in_(permitted_ids), Category.is_public == False  # noqa: E712
        ).all()
        cats = list({c.id: c for c in public + dept_cats + granted}.values())
        cats.sort(key=lambda c: c.sort_order)

    return [_to_out(c, db) for c in cats]


@router.post("/", response_model=CategoryOut, status_code=201, summary="创建分类")
def create_category(
    payload: CategoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    if db.query(Category).filter(Category.name == payload.name).first():
        raise HTTPException(status_code=409, detail="分类名称已存在")
    data = payload.model_dump()
    data["department"] = _depts_to_str(data.get("department"))
    cat = Category(**data, created_by=current_user.id)
    db.add(cat)
    db.commit()
    db.refresh(cat)
    log_action(db, action="create_category", resource_type="category",
               user_id=current_user.id, resource_id=cat.id, resource_name=cat.name)
    return _to_out(cat, db)


@router.put("/{category_id}", response_model=CategoryOut, summary="更新分类")
def update_category(
    category_id: int,
    payload: CategoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    cat = db.get(Category, category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="分类不存在")
    updates = payload.model_dump(exclude_none=True)
    if "department" in updates:
        updates["department"] = _depts_to_str(updates["department"])
    for k, v in updates.items():
        setattr(cat, k, v)
    db.commit()
    db.refresh(cat)
    return _to_out(cat, db)


@router.delete("/{category_id}", status_code=204, summary="删除分类")
def delete_category(
    category_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    cat = db.get(Category, category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="分类不存在")
    log_action(db, action="delete_category", resource_type="category",
               user_id=current_user.id, resource_id=cat.id, resource_name=cat.name)
    db.delete(cat)
    db.commit()


@router.get("/permissions/all", response_model=list[PermissionOut], summary="查询所有分类权限")
def list_all_permissions(
    db: Session = Depends(get_db),
    _: User = Depends(require_super_admin),
):
    from app.models.user import User as UserModel
    perms = db.query(CategoryPermission).all()
    result = []
    for p in perms:
        user = db.get(UserModel, p.user_id)
        cat = db.get(Category, p.category_id)
        if user and cat:
            result.append(PermissionOut(
                user_id=p.user_id,
                user_name=user.full_name,
                user_email=user.email,
                category_id=p.category_id,
                category_name=cat.name,
                can_read=p.can_read,
                can_write=p.can_write,
                can_delete=p.can_delete,
                can_manage=p.can_manage,
            ))
    return result


@router.post("/{category_id}/permissions", status_code=201, summary="授权用户访问分类")
def grant_permission(
    category_id: int,
    user_id: int,
    can_read: bool = True,
    can_write: bool = False,
    can_delete: bool = False,
    can_manage: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    from app.models.user import User as UserModel
    if not db.get(Category, category_id):
        raise HTTPException(status_code=404, detail="分类不存在")
    if not db.get(UserModel, user_id):
        raise HTTPException(status_code=404, detail="用户不存在")

    perm = db.query(CategoryPermission).filter_by(
        user_id=user_id, category_id=category_id
    ).first()
    if perm:
        perm.can_read = can_read
        perm.can_write = can_write
        perm.can_delete = can_delete
        perm.can_manage = can_manage
        perm.granted_by = current_user.id
    else:
        perm = CategoryPermission(
            user_id=user_id, category_id=category_id,
            can_read=can_read, can_write=can_write,
            can_delete=can_delete, can_manage=can_manage,
            granted_by=current_user.id,
        )
        db.add(perm)
    db.commit()
    return {"message": "权限设置成功"}


@router.delete("/{category_id}/permissions/{user_id}", status_code=204, summary="撤销用户分类权限")
def revoke_permission(
    category_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_super_admin),
):
    perm = db.query(CategoryPermission).filter_by(
        user_id=user_id, category_id=category_id
    ).first()
    if perm:
        db.delete(perm)
        db.commit()
