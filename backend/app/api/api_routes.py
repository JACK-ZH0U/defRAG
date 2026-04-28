"""
API 路由总入口：统一注册所有子路由
"""
from fastapi import APIRouter
from app.api.auth_router import router as auth_router
from app.api.category_router import router as category_router
from app.api.knowledge_base_router import router as kb_router
from app.api.document_router import router as document_router
from app.api.chat_router import router as chat_router
from app.api.user_router import router as user_router
from app.api.history_router import router as history_router
from app.api.stats_router import router as stats_router
from app.api.datasource_router import router as datasource_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth_router)
api_router.include_router(category_router)
api_router.include_router(kb_router)
api_router.include_router(document_router)
api_router.include_router(chat_router)
api_router.include_router(user_router)
api_router.include_router(history_router)
api_router.include_router(stats_router)
api_router.include_router(datasource_router)
