from __future__ import annotations
"""对话历史路由：会话的 CRUD + 消息列表"""
import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import User
from app.models.chat_session import ChatSession, ChatMessage
from app.schemas.history import SessionCreate, SessionOut, SessionDetail, MessageOut
from app.core.auth import get_current_active_user

router = APIRouter(prefix="/history", tags=["对话历史"])


def _session_to_out(s: ChatSession) -> SessionOut:
    return SessionOut(
        id=s.id,
        title=s.title,
        kb_ids=s.kb_ids,
        created_at=s.created_at,
        updated_at=s.updated_at,
        message_count=len(s.messages),
    )


@router.get("/sessions", response_model=list[SessionOut], summary="获取我的会话列表")
def list_sessions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.updated_at.desc())
        .limit(100)
        .all()
    )
    return [_session_to_out(s) for s in sessions]


@router.post("/sessions", response_model=SessionOut, summary="新建会话")
def create_session(
    payload: SessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    s = ChatSession(
        title=payload.title,
        user_id=current_user.id,
        kb_ids=json.dumps(payload.kb_ids),
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return _session_to_out(s)


@router.get("/sessions/{session_id}", response_model=SessionDetail, summary="获取会话详情（含消息）")
def get_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    s = db.get(ChatSession, session_id)
    if not s or s.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")
    messages = [
        MessageOut(
            id=m.id, session_id=m.session_id, role=m.role,
            content=m.content, sources=m.sources, mode=m.mode,
            created_at=m.created_at,
        )
        for m in s.messages
    ]
    return SessionDetail(
        id=s.id, title=s.title, kb_ids=s.kb_ids,
        created_at=s.created_at, updated_at=s.updated_at,
        message_count=len(messages), messages=messages,
    )


@router.delete("/sessions/{session_id}", status_code=204, summary="删除会话")
def delete_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    s = db.get(ChatSession, session_id)
    if not s or s.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="会话不存在")
    db.delete(s)
    db.commit()
