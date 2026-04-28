from __future__ import annotations
"""结构化数据源模型：外部数据库连接"""
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from datetime import datetime
from app.database import Base


class DataSource(Base):
    __tablename__ = "data_sources"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)           # 数据源展示名称
    db_type = Column(String(20), nullable=False)         # mysql | postgresql | sqlite
    host = Column(String(200), nullable=True)
    port = Column(Integer, nullable=True)
    database_name = Column(String(100), nullable=True)
    username = Column(String(100), nullable=True)
    password = Column(Text, nullable=True)               # 生产环境应加密存储
    extra_options = Column(Text, nullable=True)          # JSON，如 ssl、charset 等
    query_or_table = Column(Text, nullable=True)         # SQL 查询 或 表名
    kb_id = Column(Integer, ForeignKey("knowledge_bases.id", ondelete="SET NULL"), nullable=True)
    last_sync_at = Column(DateTime, nullable=True)
    sync_status = Column(String(20), default="never")    # never | syncing | success | failed
    sync_error = Column(Text, nullable=True)
    row_count = Column(Integer, default=0)               # 上次同步写入的行数
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
