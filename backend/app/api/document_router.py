from __future__ import annotations
"""
文档路由：上传、删除、查询文档及处理状态、文件预览
"""
import uuid
import shutil
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import User, UserRole
from app.models.document import Document, DocumentStatus
from app.models.knowledge_base import KnowledgeBase
from app.schemas.document import DocumentOut
from app.core.auth import get_current_active_user, has_category_read
from app.services.document_loader import process_document
from app.services.vector_store import add_chunks, delete_document_chunks
from app.services.bm25_store import invalidate_cache
from app.services.audit_service import log_action
from app.config import get_settings
from loguru import logger

settings = get_settings()
router = APIRouter(prefix="/documents", tags=["文档管理"])

ALLOWED_EXTENSIONS = {".pdf", ".doc", ".docx", ".xlsx", ".xls", ".pptx", ".txt", ".md", ".markdown"}


def _check_kb_write_permission(kb: KnowledgeBase, user: User, db: Session):
    """校验用户是否有该知识库所属分类的写权限（写权限须显式授予，部门自动权限仅给读权限）"""
    if user.role == UserRole.SUPER_ADMIN:
        return
    from app.models.permission import CategoryPermission
    perm = db.query(CategoryPermission).filter_by(
        user_id=user.id, category_id=kb.category_id
    ).first()
    if not perm or not perm.can_write:
        raise HTTPException(status_code=403, detail="无该知识库的上传权限")


def _process_in_background(document_id: int, file_path: str, filename: str, collection: str):
    """后台任务：解析文档并向量化入库"""
    from app.database import SessionLocal
    db = SessionLocal()
    doc = db.get(Document, document_id)
    if not doc:
        db.close()
        return
    try:
        doc.status = DocumentStatus.PROCESSING
        db.commit()

        chunks = process_document(file_path, source_filename=filename)
        chunk_count = add_chunks(
            collection_name=collection,
            chunks=chunks,
            document_id=document_id,
            source_filename=filename,
        )
        doc.chunk_count = chunk_count
        doc.status = DocumentStatus.READY
        db.commit()
        invalidate_cache(collection)   # BM25 缓存失效
        logger.info(f"文档 {filename} 处理完成，共 {chunk_count} 个切片")
    except Exception as e:
        doc.status = DocumentStatus.FAILED
        doc.error_message = str(e)
        db.commit()
        logger.error(f"文档 {filename} 处理失败：{e}")
    finally:
        db.close()


@router.get("/", response_model=list[DocumentOut], summary="获取文档列表")
def list_documents(
    kb_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    query = db.query(Document)
    if kb_id:
        # 先校验用户对该知识库所属分类是否有读权限
        kb = db.get(KnowledgeBase, kb_id)
        if not kb:
            raise HTTPException(status_code=404, detail="知识库不存在")
        if not has_category_read(current_user, kb.category_id, db):
            raise HTTPException(status_code=403, detail="无该知识库的访问权限")
        query = query.filter(Document.knowledge_base_id == kb_id)
    else:
        # 无 kb_id 时只返回用户有权限访问的分类下的文档
        if current_user.role != UserRole.SUPER_ADMIN:
            all_kbs = db.query(KnowledgeBase).filter(KnowledgeBase.is_active == True).all()  # noqa: E712
            allowed_kb_ids = [
                kb.id for kb in all_kbs
                if has_category_read(current_user, kb.category_id, db)
            ]
            query = query.filter(Document.knowledge_base_id.in_(allowed_kb_ids))
    return [DocumentOut.model_validate(d) for d in query.order_by(Document.created_at.desc()).all()]


@router.post("/upload", response_model=DocumentOut, status_code=202, summary="上传文档")
async def upload_document(
    kb_id: int,
    background_tasks: BackgroundTasks,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    kb = db.get(KnowledgeBase, kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail="知识库不存在")
    _check_kb_write_permission(kb, current_user, db)

    # 文件名安全校验（防路径穿越）
    raw_name = Path(file.filename or "untitled").name  # 仅保留文件名部分
    if not raw_name or raw_name in (".", "..") or "/" in raw_name or "\\" in raw_name:
        raise HTTPException(status_code=400, detail="非法文件名")

    # 文件类型校验
    suffix = Path(raw_name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型：{suffix}")

    # 文件大小校验（读取前先用 Content-Length 估算）
    content = await file.read()
    if len(content) > settings.max_file_size_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"文件过大，最大允许 {settings.max_file_size_mb} MB",
        )

    # 保存到磁盘
    upload_dir = Path(settings.upload_dir) / str(kb_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    unique_name = f"{uuid.uuid4().hex}{suffix}"
    file_path = upload_dir / unique_name
    file_path.write_bytes(content)

    # 写入数据库记录
    doc = Document(
        filename=unique_name,
        original_filename=file.filename or unique_name,
        file_type=suffix.lstrip("."),
        file_size=len(content),
        file_path=str(file_path),
        status=DocumentStatus.PENDING,
        knowledge_base_id=kb_id,
        uploaded_by=current_user.id,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    # 触发后台解析任务
    background_tasks.add_task(
        _process_in_background,
        document_id=doc.id,
        file_path=str(file_path),
        filename=doc.original_filename,
        collection=kb.chroma_collection,
    )

    log_action(
        db, action="upload_document", resource_type="document",
        user_id=current_user.id, resource_id=doc.id,
        resource_name=doc.original_filename,
        detail={"kb_id": kb_id, "file_size": len(content)},
        ip_address=request.client.host if request.client else None,
    )
    return DocumentOut.model_validate(doc)


@router.get("/{doc_id}", response_model=DocumentOut, summary="获取文档详情")
def get_document(
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    kb = db.get(KnowledgeBase, doc.knowledge_base_id)
    if kb and not has_category_read(current_user, kb.category_id, db):
        raise HTTPException(status_code=403, detail="无该文档的访问权限")
    return DocumentOut.model_validate(doc)


@router.delete("/{doc_id}", status_code=204, summary="删除文档")
def delete_document(
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    kb = db.get(KnowledgeBase, doc.knowledge_base_id)
    if kb:
        # 权限校验：写权限含删除权限（或拥有 can_delete）
        if current_user.role != UserRole.SUPER_ADMIN:
            from app.models.permission import CategoryPermission
            perm = db.query(CategoryPermission).filter_by(
                user_id=current_user.id, category_id=kb.category_id
            ).first()
            if not perm or not (perm.can_delete or perm.can_write):
                raise HTTPException(status_code=403, detail="无删除权限")
        # 删除向量库中的切片
        delete_document_chunks(kb.chroma_collection, doc_id)

    # 删除磁盘文件
    try:
        Path(doc.file_path).unlink(missing_ok=True)
    except Exception as e:
        logger.warning(f"删除文件失败：{e}")

    log_action(
        db, action="delete_document", resource_type="document",
        user_id=current_user.id, resource_id=doc.id,
        resource_name=doc.original_filename,
    )
    db.delete(doc)
    db.commit()


# MIME 类型映射
_MIME_MAP = {
    "pdf":  "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "xls":  "application/vnd.ms-excel",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "txt":  "text/plain; charset=utf-8",
    "md":   "text/plain; charset=utf-8",
    "markdown": "text/plain; charset=utf-8",
}


@router.get("/{doc_id}/file", summary="预览/下载原始文件")
def serve_document_file(
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    返回原始文件，供前端预览使用。
    PDF 直接在浏览器内预览；其他格式触发下载。
    """
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    kb = db.get(KnowledgeBase, doc.knowledge_base_id)
    if kb and not has_category_read(current_user, kb.category_id, db):
        raise HTTPException(status_code=403, detail="无该文档的访问权限")

    file_path = Path(doc.file_path).resolve()
    upload_root = Path(settings.upload_dir).resolve()
    # 路径限制：文件必须位于上传目录内
    try:
        file_path.relative_to(upload_root)
    except ValueError:
        raise HTTPException(status_code=403, detail="禁止访问")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文件已被删除或移动")

    media_type = _MIME_MAP.get(doc.file_type.lower(), "application/octet-stream")
    # PDF 设置 inline，其余设置 attachment
    disposition = "inline" if doc.file_type.lower() == "pdf" else "attachment"
    headers = {
        "Content-Disposition": f'{disposition}; filename="{doc.original_filename}"',
    }
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        headers=headers,
    )
