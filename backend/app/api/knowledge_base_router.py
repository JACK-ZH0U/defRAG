from __future__ import annotations
"""
知识库路由：在分类下创建/管理知识库
"""
import re
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import User, UserRole
from app.models.knowledge_base import KnowledgeBase
from app.models.category import Category
from app.schemas.knowledge_base import KBCreate, KBUpdate, KBOut
from app.core.auth import get_current_active_user, require_admin_or_above
from app.services.vector_store import delete_collection
from app.services.audit_service import log_action

router = APIRouter(prefix="/knowledge-bases", tags=["知识库管理"])


def _make_collection_name(kb_id: int, kb_name: str) -> str:
    """生成合法的 ChromaDB collection 名称（只保留 ASCII 字母、数字、连字符）"""
    safe = re.sub(r"[^a-z0-9\-]", "-", kb_name.lower(), flags=re.ASCII)
    safe = re.sub(r"-{2,}", "-", safe).strip("-")[:40] or "kb"
    return f"kb-{kb_id}-{safe}"


def _to_out(kb: KnowledgeBase) -> KBOut:
    return KBOut(
        id=kb.id,
        name=kb.name,
        description=kb.description,
        chroma_collection=kb.chroma_collection,
        category_id=kb.category_id,
        is_active=kb.is_active,
        document_count=len(kb.documents) if kb.documents else 0,
        created_at=kb.created_at,
    )


@router.get("/", response_model=list[KBOut], summary="获取知识库列表")
def list_kbs(
    category_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    query = db.query(KnowledgeBase).filter(KnowledgeBase.is_active == True)  # noqa: E712
    if category_id:
        query = query.filter(KnowledgeBase.category_id == category_id)
    kbs = query.all()

    # 非超级管理员只返回有权限分类下的知识库
    if current_user.role != UserRole.SUPER_ADMIN:
        from app.models.permission import CategoryPermission
        # 单独授权的分类
        permitted_cat_ids = {
            p.category_id for p in
            db.query(CategoryPermission)
            .filter(CategoryPermission.user_id == current_user.id,
                    CategoryPermission.can_read == True)  # noqa: E712
            .all()
        }
        # 公开分类
        public_cat_ids = {
            c.id for c in db.query(Category).filter(Category.is_public == True).all()  # noqa: E712
        }
        # 同部门分类（用户部门在分类的多部门列表中）
        dept_cat_ids: set = set()
        if current_user.department:
            all_cats = db.query(Category).all()
            dept_cat_ids = {
                c.id for c in all_cats
                if c.department and current_user.department in
                [d.strip() for d in c.department.split(",") if d.strip()]
            }
        allowed = permitted_cat_ids | public_cat_ids | dept_cat_ids
        kbs = [kb for kb in kbs if kb.category_id in allowed]

    return [_to_out(kb) for kb in kbs]


@router.post("/", response_model=KBOut, status_code=201, summary="创建知识库")
def create_kb(
    payload: KBCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin_or_above),
):
    if not db.get(Category, payload.category_id):
        raise HTTPException(status_code=404, detail="分类不存在")

    # 临时用 id=0 生成名称，创建后更新
    kb = KnowledgeBase(
        name=payload.name,
        description=payload.description,
        category_id=payload.category_id,
        chroma_collection="pending",
        created_by=current_user.id,
    )
    db.add(kb)
    db.flush()  # 获取自增 ID
    kb.chroma_collection = _make_collection_name(kb.id, kb.name)
    db.commit()
    db.refresh(kb)

    log_action(db, action="create_kb", resource_type="knowledge_base",
               user_id=current_user.id, resource_id=kb.id, resource_name=kb.name)
    return _to_out(kb)


@router.put("/{kb_id}", response_model=KBOut, summary="更新知识库")
def update_kb(
    kb_id: int,
    payload: KBUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin_or_above),
):
    kb = db.get(KnowledgeBase, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(kb, k, v)
    db.commit()
    db.refresh(kb)
    return _to_out(kb)


@router.delete("/{kb_id}", status_code=204, summary="删除知识库")
def delete_kb(
    kb_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin_or_above),
):
    kb = db.get(KnowledgeBase, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")

    # 删除 ChromaDB collection
    delete_collection(kb.chroma_collection)

    log_action(db, action="delete_kb", resource_type="knowledge_base",
               user_id=current_user.id, resource_id=kb.id, resource_name=kb.name)
    db.delete(kb)
    db.commit()
