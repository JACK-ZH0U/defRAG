from __future__ import annotations
"""
BM25 混合检索服务

流程：
  1. 从 ChromaDB collection 取出全量文本
  2. 建立 BM25 索引（内存，按 collection 缓存）
  3. hybrid_search() 合并向量相似度与 BM25 分数（RRF 融合）

collection 内文档更新时调用 invalidate_cache() 使缓存失效。
"""
import re
from loguru import logger

# BM25 索引缓存：{collection_name: (BM25Okapi, doc_ids, docs, metadatas)}
_bm25_cache: dict[str, tuple] = {}


def _tokenize(text: str) -> list[str]:
    """简单中英文分词：按空白 + 标点切分"""
    text = text.lower()
    tokens = re.findall(r"[\u4e00-\u9fff]|[a-z0-9]+", text)
    return tokens or [""]


def _build_bm25(collection_name: str):
    """构建并缓存指定 collection 的 BM25 索引"""
    try:
        from rank_bm25 import BM25Okapi
    except ImportError:
        logger.warning("rank_bm25 未安装，混合检索退化为纯向量检索。运行 pip install rank-bm25 安装。")
        return None

    from app.services.vector_store import get_or_create_collection
    try:
        col = get_or_create_collection(collection_name)
        count = col.count()
        if count == 0:
            return None
        result = col.get(include=["documents", "metadatas"])
        docs = result.get("documents", [])
        ids = result.get("ids", [])
        metas = result.get("metadatas", [])
        tokenized = [_tokenize(d) for d in docs]
        index = BM25Okapi(tokenized)
        _bm25_cache[collection_name] = (index, ids, docs, metas)
        logger.debug(f"BM25 索引构建完成：{collection_name}，{count} 条")
        return _bm25_cache[collection_name]
    except Exception as e:
        logger.error(f"BM25 索引构建失败 [{collection_name}]：{e}")
        return None


def invalidate_cache(collection_name: str):
    """文档更新后使该 collection 的 BM25 缓存失效"""
    _bm25_cache.pop(collection_name, None)


def hybrid_search(
    collection_names: list[str],
    query: str,
    top_k: int = 5,
    vector_weight: float = 0.6,
    bm25_weight: float = 0.4,
) -> list[dict]:
    """
    混合检索：向量相似度 + BM25，使用 RRF（倒数排名融合）合并结果。

    RRF 公式：score(d) = Σ 1/(k + rank_i(d))，k=60 为防零常数
    """
    from app.services.vector_store import search as vector_search

    # --- 向量检索 ---
    vec_results = vector_search(collection_names, query, top_k=top_k * 3)

    # --- BM25 检索 ---
    bm25_results: list[dict] = []
    query_tokens = _tokenize(query)

    for col_name in collection_names:
        cached = _bm25_cache.get(col_name) or _build_bm25(col_name)
        if not cached:
            continue
        index, ids, docs, metas = cached
        try:
            scores = index.get_scores(query_tokens)
            top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k * 3]
            for rank, idx in enumerate(top_indices):
                if scores[idx] <= 0:
                    break
                bm25_results.append({
                    "content": docs[idx],
                    "metadata": metas[idx] if metas else {},
                    "bm25_score": float(scores[idx]),
                    "bm25_rank": rank,
                })
        except Exception as e:
            logger.error(f"BM25 检索失败 [{col_name}]：{e}")

    if not bm25_results:
        # 无 BM25 结果，退化为纯向量检索
        return vec_results[:top_k]

    # --- RRF 融合 ---
    k = 60
    rrf_scores: dict[str, dict] = {}

    for rank, item in enumerate(vec_results):
        key = item["content"][:100]  # 用内容前100字作为唯一键
        if key not in rrf_scores:
            rrf_scores[key] = {"item": item, "score": 0.0}
        rrf_scores[key]["score"] += vector_weight * (1.0 / (k + rank))

    for rank, item in enumerate(bm25_results):
        key = item["content"][:100]
        if key not in rrf_scores:
            rrf_scores[key] = {"item": item, "score": 0.0}
        rrf_scores[key]["score"] += bm25_weight * (1.0 / (k + rank))

    merged = sorted(rrf_scores.values(), key=lambda x: x["score"], reverse=True)
    results = []
    for entry in merged[:top_k]:
        item = entry["item"].copy()
        item["score"] = round(entry["score"], 4)
        results.append(item)

    return results
