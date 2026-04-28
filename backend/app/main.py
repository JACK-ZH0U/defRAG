from __future__ import annotations
"""
DEFRAG FastAPI 应用入口
启动命令：uvicorn app.main:app --reload --host 0.0.0.0 --port 8080
"""
import sys
import threading
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from loguru import logger
from app.config import get_settings
from app.database import init_db
from app.api.api_routes import api_router

settings = get_settings()

# ---------------------------------------------------------------------------
# 日志配置
# ---------------------------------------------------------------------------
Path("./logs").mkdir(exist_ok=True)
logger.remove()
logger.add(sys.stdout, level=settings.log_level, colorize=True,
           format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level}</level> | {message}")
logger.add(settings.log_file, level=settings.log_level, rotation="10 MB", retention="30 days")


# ---------------------------------------------------------------------------
# 生命周期
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动与关闭钩子"""
    logger.info(f"DEFRAG 启动 | 环境: {settings.app_env} | LLM: {'启用' if settings.llm_enabled else '禁用（纯检索模式）'}")
    _security_warnings()

    # 初始化数据库表
    init_db()
    logger.info("数据库初始化完成")

    # 确保上传目录存在
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    logger.info(f"上传目录: {settings.upload_dir}")

    # 创建初始超级管理员（仅在数据库为空时）
    _ensure_default_admin()

    # 预热嵌入模型（避免第一次查询时冷启动超时）
    try:
        from app.services.vector_store import _get_embedding_function
        _get_embedding_function()
        logger.info("嵌入模型预热完成")
    except Exception as e:
        logger.warning(f"嵌入模型预热失败（不影响启动）：{e}")

    # 重置卡住的文档并在独立线程中重新处理
    _restart_pending_documents()

    yield

    logger.info("DEFRAG 关闭")


def _restart_pending_documents():
    """
    启动时将卡住的 PROCESSING 文档重置为 PENDING，
    再把所有 PENDING 文档在守护线程中重新处理，无需重新上传。
    """
    from app.database import SessionLocal
    from app.models.document import Document, DocumentStatus
    from app.api.document_router import _process_in_background

    db = SessionLocal()
    try:
        # 重置上次中断遗留的"处理中"文档
        stuck = db.query(Document).filter(
            Document.status == DocumentStatus.PROCESSING
        ).all()
        for doc in stuck:
            doc.status = DocumentStatus.PENDING
        if stuck:
            db.commit()
            logger.warning(f"重置了 {len(stuck)} 个中断的文档，将自动重新处理")

        # 找出所有待处理文档
        pending = db.query(Document).filter(
            Document.status == DocumentStatus.PENDING
        ).all()

        if not pending:
            return

        logger.info(f"发现 {len(pending)} 个待处理文档，启动后台处理线程...")

        # 逐个在守护线程中处理（守护线程随主进程退出，不会阻塞关闭）
        from app.models.knowledge_base import KnowledgeBase
        for doc in pending:
            kb = db.get(KnowledgeBase, doc.knowledge_base_id)
            if not kb or not Path(doc.file_path).exists():
                doc.status = DocumentStatus.FAILED
                doc.error_message = "文件不存在，请重新上传"
                db.commit()
                continue
            t = threading.Thread(
                target=_process_in_background,
                args=(doc.id, doc.file_path, doc.original_filename, kb.chroma_collection),
                daemon=True,
            )
            t.start()
    finally:
        db.close()


def _security_warnings():
    """启动时检查高危安全配置，打印警告"""
    from app.config import _DEFAULT_SECRET
    if settings.secret_key == _DEFAULT_SECRET:
        logger.warning(
            "*** 安全警告：SECRET_KEY 仍为默认值！"
            "请在 .env 中设置随机字符串，例如：\n"
            "SECRET_KEY=$(python -c \"import secrets; print(secrets.token_hex(32))\")"
        )
    if settings.is_production and settings.secret_key == _DEFAULT_SECRET:
        raise RuntimeError("生产环境禁止使用默认 SECRET_KEY，请立即修改 .env 配置！")


def _ensure_default_admin():
    """首次启动时创建默认超级管理员账号"""
    from app.database import SessionLocal
    from app.models.user import User, UserRole
    from app.core.security import hash_password
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            admin = User(
                email="admin@defrag.local",
                full_name="超级管理员",
                hashed_password=hash_password("admin123456"),
                role=UserRole.SUPER_ADMIN,
            )
            db.add(admin)
            db.commit()
            logger.warning(
                "已创建默认管理员账号：admin@defrag.local / admin123456\n"
                "请立即登录后修改密码！"
            )
    finally:
        db.close()


# ---------------------------------------------------------------------------
# FastAPI 应用
# ---------------------------------------------------------------------------

app = FastAPI(
    title="DEFRAG 企业知识库系统",
    description="基于 RAG 的企业内部知识检索与问答系统",
    version="1.0.0",
    lifespan=lifespan,
    # 生产环境关闭 Swagger / ReDoc，避免暴露接口文档
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)

# CORS：使用配置文件中的白名单，不再硬编码 *
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

# 注册路由
app.include_router(api_router)


@app.get("/", include_in_schema=False)
def root():
    fe = Path("../frontend_web/index.html")
    if fe.exists():
        return FileResponse(str(fe))
    return {"name": settings.app_name, "version": "1.0.0", "status": "running"}


@app.get("/health", tags=["健康检查"])
def health():
    return {"status": "ok"}
