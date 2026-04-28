from __future__ import annotations
"""统计数据路由：概览、查询趋势、热门问题、知识库使用量"""
from collections import Counter
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.database import get_db
from app.models.user import User
from app.models.category import Category
from app.models.knowledge_base import KnowledgeBase
from app.models.document import Document, DocumentStatus
from app.models.audit_log import AuditLog
from app.schemas.stats import StatsOverview, DailyQueryCount, TopQuery, KBUsage
from app.core.auth import get_current_active_user, require_roles
from app.models.user import UserRole

router = APIRouter(prefix="/stats", tags=["数据统计"])


@router.get("/overview", response_model=StatsOverview, summary="数据概览")
def get_overview(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.CATEGORY_ADMIN)),
):
    total_users = db.query(User).count()
    total_cats = db.query(Category).count()
    total_kbs = db.query(KnowledgeBase).count()
    total_docs = db.query(Document).count()
    docs_ready = db.query(Document).filter(Document.status == DocumentStatus.READY).count()
    docs_proc = db.query(Document).filter(
        Document.status.in_([DocumentStatus.PENDING, DocumentStatus.PROCESSING])
    ).count()
    docs_failed = db.query(Document).filter(Document.status == DocumentStatus.FAILED).count()
    total_chunks = db.query(func.sum(Document.chunk_count)).scalar() or 0
    total_queries = db.query(AuditLog).filter(AuditLog.action == "chat_query").count()

    return StatsOverview(
        total_users=total_users,
        total_categories=total_cats,
        total_kbs=total_kbs,
        total_documents=total_docs,
        total_chunks=int(total_chunks),
        total_queries=total_queries,
        docs_ready=docs_ready,
        docs_processing=docs_proc,
        docs_failed=docs_failed,
    )


@router.get("/queries/daily", response_model=list[DailyQueryCount], summary="近 30 天每日查询量")
def daily_queries(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.CATEGORY_ADMIN)),
):
    since = datetime.utcnow() - timedelta(days=30)
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.action == "chat_query", AuditLog.created_at >= since)
        .all()
    )
    counter: Counter = Counter()
    for log in logs:
        day = log.created_at.strftime("%Y-%m-%d")
        counter[day] += 1

    result = []
    for i in range(30):
        day = (datetime.utcnow() - timedelta(days=29 - i)).strftime("%Y-%m-%d")
        result.append(DailyQueryCount(date=day, count=counter.get(day, 0)))
    return result


@router.get("/queries/top", response_model=list[TopQuery], summary="最频繁的 Top 15 问题")
def top_queries(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.CATEGORY_ADMIN)),
):
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.action == "chat_query")
        .order_by(AuditLog.created_at.desc())
        .limit(2000)
        .all()
    )
    counter: Counter = Counter()
    for log in logs:
        try:
            detail = log.detail if isinstance(log.detail, dict) else {}
            q = detail.get("query", "").strip()
            if q:
                counter[q] += 1
        except Exception:
            pass
    return [TopQuery(query=q, count=c) for q, c in counter.most_common(15)]


@router.get("/kbs/usage", response_model=list[KBUsage], summary="各知识库查询次数")
def kb_usage(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.CATEGORY_ADMIN)),
):
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.action == "chat_query")
        .all()
    )
    counter: Counter = Counter()
    for log in logs:
        try:
            detail = log.detail if isinstance(log.detail, dict) else {}
            for kb_id in detail.get("kb_ids", []):
                counter[int(kb_id)] += 1
        except Exception:
            pass

    kbs = db.query(KnowledgeBase).all()
    kb_map = {kb.id: kb.name for kb in kbs}

    result = []
    for kb in kbs:
        result.append(KBUsage(
            kb_id=kb.id,
            kb_name=kb.name,
            query_count=counter.get(kb.id, 0),
        ))
    result.sort(key=lambda x: x.query_count, reverse=True)
    return result
