from __future__ import annotations
"""
对话/检索路由
支持：RAG 问答模式 + 纯关键词搜索模式 + 混合检索模式
支持：会话历史保存（session_id）
"""
import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import User, UserRole
from app.models.knowledge_base import KnowledgeBase
from app.models.chat_session import ChatSession, ChatMessage
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.document import DocumentChunkOut
from app.core.auth import get_current_active_user, has_category_read
from app.services.vector_store import search, keyword_search
from app.services.bm25_store import hybrid_search
from app.services.llm_service import llm_service
from app.services.audit_service import log_action
from app.config import get_settings

settings = get_settings()
router = APIRouter(prefix="/chat", tags=["对话检索"])


@router.post("/query", response_model=ChatResponse, summary="知识库问答")
async def query(
    payload: ChatRequest,
    session_id: int | None = None,       # 可选：传入则自动保存消息到会话
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    RAG 问答、关键词检索或混合检索。
    mode 可选值：rag | keyword | hybrid
    传入 session_id 时，问答结果自动追加到该会话的历史记录中。
    """
    # 权限校验
    kbs = []
    for kb_id in payload.knowledge_base_ids:
        kb = db.get(KnowledgeBase, kb_id)
        if not kb:
            raise HTTPException(status_code=404, detail=f"知识库 {kb_id} 不存在")
        if not has_category_read(current_user, kb.category_id, db):
            raise HTTPException(status_code=403, detail=f"无知识库 {kb.name} 的访问权限")
        kbs.append(kb)

    collection_names = [kb.chroma_collection for kb in kbs]

    # 检索
    mode = payload.mode or "rag"
    if mode == "keyword":
        raw_results = keyword_search(collection_names, payload.query, top_k=payload.top_k)
    elif mode == "hybrid":
        raw_results = hybrid_search(collection_names, payload.query, top_k=payload.top_k)
    else:
        raw_results = search(collection_names, payload.query, top_k=payload.top_k)

    # 转换为 Schema
    sources = []
    for r in raw_results:
        meta = r.get("metadata", {})
        sources.append(DocumentChunkOut(
            document_id=int(meta.get("document_id", 0)) if str(meta.get("document_id", "0")).isdigit() else 0,
            original_filename=meta.get("source_filename", "未知"),
            chunk_index=int(meta.get("chunk_index", 0)),
            content=r["content"],
            score=r["score"],
        ))

    # 生成答案
    llm_response = await llm_service.generate(
        question=payload.query,
        context_chunks=raw_results,
    )

    # 保存到会话历史
    if session_id is not None:
        session = db.get(ChatSession, session_id)
        if session and session.user_id == current_user.id:
            # 保存用户问题
            db.add(ChatMessage(
                session_id=session_id,
                role="user",
                content=payload.query,
                sources="[]",
                mode=mode,
            ))
            # 保存助手回答
            sources_json = json.dumps(
                [{"filename": s.original_filename, "chunk": s.chunk_index, "score": s.score}
                 for s in sources],
                ensure_ascii=False,
            )
            db.add(ChatMessage(
                session_id=session_id,
                role="assistant",
                content=llm_response.answer,
                sources=sources_json,
                mode=mode,
            ))
            # 若会话无标题，用第一条问题自动命名
            if not session.title:
                session.title = payload.query[:50]
            # 更新 kb_ids
            session.kb_ids = json.dumps(payload.knowledge_base_ids)
            db.commit()

    # 写入问答审计日志
    log_action(
        db, action="chat_query", resource_type="chat",
        user_id=current_user.id,
        detail={
            "query": payload.query[:200],
            "mode": mode,
            "kb_ids": payload.knowledge_base_ids,
            "result_count": len(sources),
            "session_id": session_id,
        },
    )

    return ChatResponse(
        query=payload.query,
        answer=llm_response.answer,
        sources=sources,
        mode=mode,
        llm_enabled=settings.llm_enabled,
        model_used=llm_response.model if settings.llm_enabled else None,
    )


@router.get("/health/llm", summary="检查 LLM 服务状态")
async def llm_health():
    """返回 Ollama 服务健康状态，便于前端判断是否显示 LLM 警告"""
    return await llm_service.check_ollama_health()
