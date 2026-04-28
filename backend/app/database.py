from __future__ import annotations
"""
数据库连接与会话管理
支持 SQLite（开发）和 PostgreSQL（生产）
"""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from app.config import get_settings

settings = get_settings()


def _make_engine():
    url = settings.database_url
    if url.startswith("sqlite"):
        # SQLite 多线程配置：连接池大小 5，允许跨线程复用
        # 不用 StaticPool（单连接），避免并发请求时数据库锁冲突
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 15},
            pool_size=5,
            max_overflow=10,
            pool_timeout=20,
            echo=(not settings.is_production),
        )
        # 为每个 SQLite 连接启用外键约束 + WAL 模式（并发读写不互相阻塞）
        @event.listens_for(engine, "connect")
        def set_sqlite_pragma(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
        return engine
    else:
        return create_engine(
            url,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            echo=False,
        )


engine = _make_engine()

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类"""
    pass


def get_db():
    """FastAPI 依赖注入：提供数据库会话，请求结束后自动关闭"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """初始化数据库（创建所有表）。在应用启动时调用。"""
    from app.models import user, category, knowledge_base, document, audit_log  # noqa: F401
    Base.metadata.create_all(bind=engine)
    _migrate_add_columns()


def _migrate_add_columns():
    """安全地为已存在的表追加新列（幂等，列已存在时跳过）。"""
    migrations = [
        ("users",      "department", "VARCHAR(64)"),
        ("categories", "department", "VARCHAR(64)"),
    ]
    with engine.connect() as conn:
        for table, col, col_type in migrations:
            try:
                conn.execute(
                    __import__("sqlalchemy").text(
                        f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"
                    )
                )
                conn.commit()
            except Exception:
                pass  # 列已存在，忽略
