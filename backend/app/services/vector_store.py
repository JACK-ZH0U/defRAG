from __future__ import annotations
"""
向量存储服务（ChromaDB）
负责：
  1. 初始化 ChromaDB 客户端
  2. 管理 Collection（对应知识库）
  3. 文档向量化入库
  4. 相似度检索
"""
#from __future__ import annotations
import hashlib
from typing import TYPE_CHECKING
from loguru import logger

from app.config import get_settings
from app.services.document_loader import TextChunk

if TYPE_CHECKING:
    import chromadb

settings = get_settings()

# ---------------------------------------------------------------------------
# 嵌入模型（全局单例，懒加载）
# ---------------------------------------------------------------------------
_embedding_fn = None


def _get_embedding_function():
    """
    懒加载嵌入模型。
    默认使用 sentence-transformers（本地 CPU 推理，不需要网络）。
    """
    global _embedding_fn
    if _embedding_fn is not None:
        return _embedding_fn

    try:
        from chromadb.utils import embedding_functions
        _embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=settings.embedding_model,
            device=settings.embedding_device,
        )
        logger.info(f"嵌入模型加载完成：{settings.embedding_model} ({settings.embedding_device})")
    except Exception as e:
        logger.error(f"嵌入模型加载失败，将使用 ChromaDB 默认嵌入：{e}")
        _embedding_fn = None  # ChromaDB 会回退到内置模型

    return _embedding_fn


# ---------------------------------------------------------------------------
# ChromaDB 客户端（全局单例）
# ---------------------------------------------------------------------------
_chroma_client: "chromadb.Client | None" = None


def get_chroma_client() -> "chromadb.Client":
    global _chroma_client
    if _chroma_client is not None:
        return _chroma_client

    import chromadb

    if settings.chroma_mode == "local":
        # 本地文件持久化模式（无需独立服务）
        _chroma_client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
        logger.info(f"ChromaDB 本地模式：{settings.chroma_persist_dir}")
    else:
        # HTTP 模式（连接独立 ChromaDB 服务）
        _chroma_client = chromadb.HttpClient(
            host=settings.chroma_host,
            port=settings.chroma_port,
        )
        logger.info(f"ChromaDB HTTP 模式：{settings.chroma_host}:{settings.chroma_port}")

    return _chroma_client


# ---------------------------------------------------------------------------
# Collection 管理
# ---------------------------------------------------------------------------

def get_or_create_collection(collection_name: str) -> "chromadb.Collection":
    """获取或创建指定名称的 ChromaDB collection"""
    client = get_chroma_client()
    embedding_fn = _get_embedding_function()
    kwargs = {"name": collection_name}
    if embedding_fn:
        kwargs["embedding_function"] = embedding_fn
    return client.get_or_create_collection(**kwargs)


def delete_collection(collection_name: str) -> None:
    """删除 collection（知识库被删除时调用）"""
    client = get_chroma_client()
    try:
        client.delete_collection(name=collection_name)
        logger.info(f"ChromaDB collection 已删除：{collection_name}")
    except Exception as e:
        logger.warning(f"删除 collection {collection_name} 失败（可能不存在）：{e}")


# ---------------------------------------------------------------------------
# 文档向量化入库
# ---------------------------------------------------------------------------

def add_chunks(
    collection_name: str,
    chunks: list[TextChunk],
    document_id: int,
    source_filename: str,
) -> int:
    """
    将文本切片向量化并写入 ChromaDB。
    :returns: 成功写入的切片数量
    """
    if not chunks:
        return 0

    collection = get_or_create_collection(collection_name)

    ids = []
    documents = []
    metadatas = []

    for chunk in chunks:
        # 生成确定性 ID：document_id + chunk_index
        chunk_id = f"doc_{document_id}_chunk_{chunk.chunk_index}"
        ids.append(chunk_id)
        documents.append(chunk.content)
        metadatas.append({
            "document_id": str(document_id),
            "source_filename": source_filename,
            "chunk_index": chunk.chunk_index,
            **chunk.metadata,
        })

    # ChromaDB 支持批量 upsert（若 ID 已存在则覆盖）
    collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
    logger.info(f"写入 {len(chunks)} 个切片到 collection {collection_name}")
    return len(chunks)


def delete_document_chunks(collection_name: str, document_id: int) -> None:
    """删除指定文档的所有切片（文档被删除时调用）"""
    try:
        collection = get_or_create_collection(collection_name)
        collection.delete(where={"document_id": str(document_id)})
        logger.info(f"已删除 document_id={document_id} 的所有切片")
    except Exception as e:
        logger.error(f"删除文档切片失败：{e}")


# ---------------------------------------------------------------------------
# 相似度检索
# ---------------------------------------------------------------------------

def search(
    collection_names: list[str],
    query: str,
    top_k: int | None = None,
) -> list[dict]:
    """
    在多个 collection 中执行向量相似度检索。

    :param collection_names: 要检索的 collection 列表
    :param query:            用户问题
    :param top_k:            每个 collection 返回的最大结果数
    :returns: 排序后的匹配切片列表，每项包含 content / metadata / score
    """
    top_k = top_k or settings.retrieval_top_k
    results = []

    for col_name in collection_names:
        try:
            collection = get_or_create_collection(col_name)
            count = collection.count()
            if count == 0:
                continue

            response = collection.query(
                query_texts=[query],
                n_results=min(top_k, count),
                include=["documents", "metadatas", "distances"],
            )
            docs = response.get("documents", [[]])[0]
            metas = response.get("metadatas", [[]])[0]
            dists = response.get("distances", [[]])[0]

            for doc, meta, dist in zip(docs, metas, dists):
                # ChromaDB 返回的是距离（越小越相近），转为相似度分数
                score = 1.0 - float(dist)
                results.append({
                    "content": doc,
                    "metadata": meta,
                    "score": round(score, 4),
                    "collection": col_name,
                })
        except Exception as e:
            logger.error(f"检索 collection {col_name} 失败：{e}")

    # 按相似度降序排序，取 top_k
    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:top_k]


def keyword_search(
    collection_names: list[str],
    keyword: str,
    top_k: int | None = None,
) -> list[dict]:
    """
    关键词全文检索（ChromaDB 的 where_document contains 过滤）
    注意：ChromaDB 的关键词搜索能力有限，建议生产环境配合 Elasticsearch
    """
    top_k = top_k or settings.retrieval_top_k
    results = []

    for col_name in collection_names:
        try:
            collection = get_or_create_collection(col_name)
            response = collection.get(
                where_document={"$contains": keyword},
                include=["documents", "metadatas"],
                limit=top_k,
            )
            docs = response.get("documents", [])
            metas = response.get("metadatas", [])

            for doc, meta in zip(docs, metas):
                results.append({
                    "content": doc,
                    "metadata": meta,
                    "score": 1.0,  # 关键词检索无相似度分数
                    "collection": col_name,
                })
        except Exception as e:
            logger.error(f"关键词检索 collection {col_name} 失败：{e}")

    return results[:top_k]
