"""
知识库问答页面
支持 RAG 问答 + 纯关键词检索两种模式
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
from utils.api_client import require_login, get, post

st.set_page_config(page_title="知识库问答 - DEFRAG", layout="wide")
require_login()

st.title("💬 知识库问答")

# ---------------------------------------------------------------------------
# 侧边栏：选择知识库与检索模式
# ---------------------------------------------------------------------------
with st.sidebar:
    st.subheader("检索设置")

    # 获取可访问的知识库列表
    kbs_data = get("/knowledge-bases/") or []
    kb_options = {kb["name"]: kb["id"] for kb in kbs_data}

    if not kbs_data:
        st.warning("暂无可访问的知识库，请先在「知识库管理」中创建分类和知识库")
    selected_kb_names = st.multiselect(
        "选择知识库（可多选）",
        options=list(kb_options.keys()),
        default=[list(kb_options.keys())[0]] if kb_options else [],
    )

    mode = st.radio("检索模式", ["RAG 智能问答", "关键词搜索"], horizontal=True)
    top_k = st.slider("最大检索片段数", 1, 20, 5)
    st.divider()
    if st.button("清空对话历史"):
        st.session_state["messages"] = []
        st.rerun()

# ---------------------------------------------------------------------------
# 主区域：对话界面
# ---------------------------------------------------------------------------

if "messages" not in st.session_state:
    st.session_state["messages"] = []

# 展示历史消息
for msg in st.session_state["messages"]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("sources"):
            with st.expander(f"查看引用来源（{len(msg['sources'])} 条）"):
                for i, src in enumerate(msg["sources"], 1):
                    st.markdown(f"**[{i}] {src['original_filename']}**（片段 {src['chunk_index']}，相关度：{src['score']:.2%}）")
                    st.text(src["content"][:400] + ("..." if len(src["content"]) > 400 else ""))
                    st.divider()

# 输入框
if prompt := st.chat_input("请输入您的问题..."):
    if not selected_kb_names:
        st.error("请先在左侧选择至少一个知识库")
        st.stop()

    kb_ids = [kb_options[name] for name in selected_kb_names]
    query_mode = "rag" if "RAG" in mode else "keyword"

    # 显示用户消息
    st.session_state["messages"].append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # 调用 API
    with st.chat_message("assistant"):
        with st.spinner("检索中..."):
            result = post("/chat/query", {
                "query": prompt,
                "knowledge_base_ids": kb_ids,
                "mode": query_mode,
                "top_k": top_k,
            })

        if result:
            st.markdown(result["answer"])
            if not result.get("llm_enabled"):
                st.caption("ℹ️ 当前为纯检索模式，以上为原始文档片段摘要")

            sources = result.get("sources", [])
            if sources:
                with st.expander(f"查看引用来源（{len(sources)} 条）"):
                    for i, src in enumerate(sources, 1):
                        st.markdown(f"**[{i}] {src['original_filename']}**（片段 {src['chunk_index']}，相关度：{src['score']:.2%}）")
                        st.text(src["content"][:400] + ("..." if len(src["content"]) > 400 else ""))
                        st.divider()

            st.session_state["messages"].append({
                "role": "assistant",
                "content": result["answer"],
                "sources": result.get("sources", []),
            })
