from __future__ import annotations
"""
审计日志服务
记录所有敏感操作，供管理员查阅
"""
from datetime import datetime
from sqlalchemy.orm import Session
from app.models.audit_log import AuditLog
from loguru import logger


def log_action(
    db: Session,
    *,
    action: str,
    resource_type: str,
    user_id: int | None = None,
    resource_id: str | int | None = None,
    resource_name: str | None = None,
    detail: dict | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    """
    写入一条审计日志（同步版本）。

    常用 action 值：
      upload_document / delete_document / create_kb / delete_kb
      create_category / delete_category
      create_user / update_user / delete_user
      chat_query
    """
    entry = AuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        resource_name=resource_name,
        detail=detail,
        ip_address=ip_address,
        created_at=datetime.utcnow(),
    )
    try:
        db.add(entry)
        db.commit()
        db.refresh(entry)
        logger.debug(f"审计日志：user={user_id} action={action} resource={resource_type}/{resource_id}")
    except Exception as e:
        db.rollback()
        logger.error(f"写入审计日志失败：{e}")
    return entry


def get_logs(
    db: Session,
    *,
    user_id: int | None = None,
    resource_type: str | None = None,
    action: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[AuditLog]:
    """查询审计日志，支持按用户、资源类型、操作过滤"""
    query = db.query(AuditLog).order_by(AuditLog.created_at.desc())
    if user_id is not None:
        query = query.filter(AuditLog.user_id == user_id)
    if resource_type:
        query = query.filter(AuditLog.resource_type == resource_type)
    if action:
        query = query.filter(AuditLog.action == action)
    return query.offset(offset).limit(limit).all()
