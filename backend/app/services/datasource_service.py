from __future__ import annotations
"""
结构化数据源同步服务

支持：MySQL、PostgreSQL、SQLite
每行记录转为 "字段名: 值, ..." 格式文本，写入指定知识库的 ChromaDB collection。
"""
import json
from datetime import datetime
from loguru import logger
from sqlalchemy.orm import Session
from app.core.security import decrypt_field


def _get_connection(ds):
    """根据数据源配置建立数据库连接（密码自动解密）"""
    db_type = ds.db_type.lower()
    plain_password = decrypt_field(ds.password or "")

    if db_type == "sqlite":
        import sqlite3
        conn = sqlite3.connect(ds.database_name or ":memory:")
        conn.row_factory = sqlite3.Row
        return conn, "sqlite"
    elif db_type in ("mysql", "mariadb"):
        try:
            import pymysql
        except ImportError:
            raise RuntimeError("请先安装 pymysql：pip install pymysql")
        conn = pymysql.connect(
            host=ds.host or "localhost",
            port=ds.port or 3306,
            user=ds.username or "",
            password=plain_password,
            database=ds.database_name or "",
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
        )
        return conn, "mysql"
    elif db_type in ("postgresql", "postgres"):
        try:
            import psycopg2
            import psycopg2.extras
        except ImportError:
            raise RuntimeError("请先安装 psycopg2：pip install psycopg2-binary")
        conn = psycopg2.connect(
            host=ds.host or "localhost",
            port=ds.port or 5432,
            user=ds.username or "",
            password=plain_password,
            dbname=ds.database_name or "",
        )
        return conn, "pg"
    else:
        raise ValueError(f"不支持的数据库类型：{db_type}")


def test_connection(ds) -> tuple[bool, str]:
    """测试连接是否可用，返回 (success, message)"""
    try:
        conn, db_type = _get_connection(ds)
        if db_type == "sqlite":
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
        elif db_type == "mysql":
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1")
        else:
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            cursor.close()
        conn.close()
        return True, "连接成功"
    except Exception as e:
        return False, str(e)


def _row_to_text(row: dict, table_or_query: str = "") -> str:
    """将一行数据库记录转换为可索引文本"""
    parts = []
    for k, v in row.items():
        if v is None:
            continue
        parts.append(f"{k}: {v}")
    return ", ".join(parts)


def sync_datasource(ds_id: int, db: Session) -> dict:
    """
    执行数据源同步：读取数据 → 转文本 → 写入 ChromaDB
    返回 {"success": bool, "rows_synced": int, "message": str}
    """
    from app.models.data_source import DataSource
    from app.models.knowledge_base import KnowledgeBase
    from app.services.vector_store import get_or_create_collection
    from app.services.bm25_store import invalidate_cache

    ds = db.get(DataSource, ds_id)
    if not ds:
        return {"success": False, "rows_synced": 0, "message": "数据源不存在"}

    kb = db.get(KnowledgeBase, ds.kb_id) if ds.kb_id else None
    if not kb:
        return {"success": False, "rows_synced": 0, "message": "未绑定知识库或知识库不存在"}

    # 标记同步中
    ds.sync_status = "syncing"
    db.commit()

    try:
        conn, db_type = _get_connection(ds)
        sql = ds.query_or_table or ""
        if not sql:
            return {"success": False, "rows_synced": 0, "message": "未配置 SQL 查询或表名"}

        # 若输入的是表名（无空格），自动包装为 SELECT *
        if " " not in sql.strip():
            sql = f"SELECT * FROM {sql.strip()}"

        rows = []
        if db_type == "sqlite":
            cursor = conn.cursor()
            cursor.execute(sql)
            col_names = [d[0] for d in cursor.description]
            for row in cursor.fetchall():
                rows.append(dict(zip(col_names, row)))
            conn.close()
        elif db_type == "mysql":
            with conn.cursor() as cursor:
                cursor.execute(sql)
                rows = list(cursor.fetchall())
            conn.close()
        else:  # pg
            cursor = conn.cursor()
            cursor.execute(sql)
            col_names = [d[0] for d in cursor.description]
            for row in cursor.fetchall():
                rows.append(dict(zip(col_names, row)))
            cursor.close()
            conn.close()

        if not rows:
            ds.sync_status = "success"
            ds.row_count = 0
            ds.last_sync_at = datetime.utcnow()
            ds.sync_error = None
            db.commit()
            return {"success": True, "rows_synced": 0, "message": "查询结果为空"}

        # 将行转为文本并写入 ChromaDB
        collection = get_or_create_collection(kb.chroma_collection)

        # 先删除该数据源之前写入的旧 chunks（通过 metadata 过滤）
        try:
            collection.delete(where={"datasource_id": str(ds_id)})
        except Exception:
            pass

        ids, documents, metadatas = [], [], []
        for i, row in enumerate(rows):
            text = _row_to_text(dict(row), sql)
            chunk_id = f"ds_{ds_id}_row_{i}"
            ids.append(chunk_id)
            documents.append(text)
            metadatas.append({
                "datasource_id": str(ds_id),
                "datasource_name": ds.name,
                "source_filename": f"[数据源] {ds.name}",
                "chunk_index": i,
                "document_id": f"ds_{ds_id}",
                "row_data": json.dumps(dict(row), ensure_ascii=False, default=str)[:500],
            })

        collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
        invalidate_cache(kb.chroma_collection)

        ds.sync_status = "success"
        ds.row_count = len(rows)
        ds.last_sync_at = datetime.utcnow()
        ds.sync_error = None
        db.commit()

        logger.info(f"数据源 [{ds.name}] 同步完成，共 {len(rows)} 行")
        return {"success": True, "rows_synced": len(rows), "message": f"同步成功，共 {len(rows)} 行"}

    except Exception as e:
        ds.sync_status = "failed"
        ds.sync_error = str(e)[:500]
        db.commit()
        logger.error(f"数据源 [{ds.name}] 同步失败：{e}")
        return {"success": False, "rows_synced": 0, "message": str(e)}
