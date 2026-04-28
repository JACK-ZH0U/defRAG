"""
文档管理页面
支持上传、查看状态、删除文档
"""
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
from utils.api_client import require_login, get, post, delete, current_role

st.set_page_config(page_title="文档管理 - DEFRAG", layout="wide")
require_login()

st.title("📄 文档管理")
role = current_role()

# 获取当前用户的分类级权限
_perm_data = get("/auth/me/permissions") or {}
_is_super = _perm_data.get("is_super_admin", False)
_cat_perms: dict = _perm_data.get("permissions", {})  # {category_id: {can_read, can_write, can_delete, ...}}


def _can_write_cat(category_id: int) -> bool:
    if _is_super:
        return True
    p = _cat_perms.get(category_id) or _cat_perms.get(str(category_id))
    return bool(p and p.get("can_write"))


def _can_delete_cat(category_id: int) -> bool:
    if _is_super:
        return True
    p = _cat_perms.get(category_id) or _cat_perms.get(str(category_id))
    return bool(p and (p.get("can_delete") or p.get("can_write")))


can_upload_any = _is_super or any(p.get("can_write") for p in _cat_perms.values())

# ---------------------------------------------------------------------------
# 侧边栏：选择知识库过滤
# ---------------------------------------------------------------------------
with st.sidebar:
    st.subheader("筛选")
    kbs = get("/knowledge-bases/") or []
    kb_options = {"全部": None}
    kb_options.update({kb["name"]: kb["id"] for kb in kbs})
    selected_kb = st.selectbox("知识库", options=list(kb_options.keys()))
    kb_id = kb_options[selected_kb]
    st.caption("上传后系统会在后台自动解析并入库")

# ---------------------------------------------------------------------------
# 上传区域
# ---------------------------------------------------------------------------
if can_upload_any:
    st.subheader("上传文档")
    upload_kb_names = {kb["name"]: kb["id"] for kb in kbs if _can_write_cat(kb["category_id"])}
    if not upload_kb_names:
        st.warning("请先在「知识库管理」中创建知识库，再上传文档")
    else:
        with st.form("upload_form", clear_on_submit=True):
            target_kb = st.selectbox("目标知识库", options=list(upload_kb_names.keys()))
            uploaded_files = st.file_uploader(
                "选择文件",
                type=["pdf", "docx", "xlsx", "xls", "pptx", "txt", "md"],
                accept_multiple_files=True,
                help="支持 PDF / Word / Excel / PPT / TXT / Markdown，单文件最大 50 MB",
            )
            if st.form_submit_button("开始上传") and uploaded_files:
                target_kb_id = upload_kb_names[target_kb]
                bar = st.progress(0, text="准备上传...")
                for i, f in enumerate(uploaded_files):
                    bar.progress((i) / len(uploaded_files), text=f"正在上传 {f.name}...")
                    res = post(
                        f"/documents/upload?kb_id={target_kb_id}",
                        files={"file": (f.name, f.read(), f.type or "application/octet-stream")},
                    )
                    if res:
                        st.toast(f"✓ {f.name} 上传成功", icon="✅")
                bar.progress(1.0, text="上传完成，后台处理中...")
                time.sleep(1)
                st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# 获取文档列表
# ---------------------------------------------------------------------------
params = {}
if kb_id:
    params["kb_id"] = kb_id
docs = get("/documents/", params=params) or []

# 建立 kb_id -> category_id 映射，用于判断文档级删除权限
_kb_cat_map: dict = {kb["id"]: kb["category_id"] for kb in kbs}

# ---------------------------------------------------------------------------
# 处理进度横幅
# ---------------------------------------------------------------------------
active_docs = [d for d in docs if d["status"] in ("pending", "processing")]
if active_docs:
    with st.container(border=True):
        st.markdown("#### ⚙️ 后台处理进度")
        st.caption("以下文档正在处理中，处理完成后自动就绪，期间可正常使用系统")

        for doc in active_docs:
            col_name, col_status, col_time = st.columns([4, 2, 3])

            col_name.markdown(f"**{doc['original_filename']}**")

            is_pdf = doc["file_type"].lower() == "pdf"
            if doc["status"] == "pending":
                col_status.info("⏳ 排队中")
            else:
                if is_pdf:
                    col_status.warning("🔍 OCR 识别中")
                else:
                    col_status.warning("⚙️ 解析切片中")

            # 计算耗时
            try:
                updated = datetime.fromisoformat(doc["updated_at"].replace("Z", "+00:00"))
                if updated.tzinfo is None:
                    updated = updated.replace(tzinfo=timezone.utc)
                elapsed = int((datetime.now(timezone.utc) - updated).total_seconds())
                mins, secs = divmod(elapsed, 60)
                elapsed_str = f"{mins}分{secs}秒" if mins else f"{secs}秒"
                col_time.caption(f"已耗时 {elapsed_str}")
            except Exception:
                col_time.caption("")

            # 进度条（不定长动画）
            if is_pdf:
                hint = "PDF 扫描件 OCR 较慢，每页约 10-30 秒，请耐心等待"
            else:
                hint = "正在解析文档内容并写入知识库..."
            st.progress(0.0 if doc["status"] == "pending" else 0.5, text=hint)
            st.markdown("---")

        st.caption(f"共 {len(active_docs)} 个文档处理中，页面每 3 秒自动刷新")

    time.sleep(3)
    st.rerun()

# ---------------------------------------------------------------------------
# 文档列表
# ---------------------------------------------------------------------------
st.subheader("文档列表")

STATUS_LABELS = {
    "pending":    ("⏳", "等待处理", "normal"),
    "processing": ("⚙️", "处理中",  "normal"),
    "ready":      ("✅", "就绪",    "normal"),
    "failed":     ("❌", "失败",    "normal"),
}

ready_docs  = [d for d in docs if d["status"] == "ready"]
failed_docs = [d for d in docs if d["status"] == "failed"]

if not docs:
    st.info("该知识库暂无文档，请上传文件")
else:
    # 就绪文档
    if ready_docs:
        cols = st.columns([4, 2, 2, 2, 1])
        for col, header in zip(cols, ["文件名", "类型", "大小", "切片数", "操作"]):
            col.markdown(f"**{header}**")
        st.divider()
        for doc in ready_docs:
            c1, c2, c3, c4, c5 = st.columns([4, 2, 2, 2, 1])
            c1.write(doc["original_filename"])
            c2.write(doc["file_type"].upper())
            size_kb = doc["file_size"] / 1024
            c3.write(f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb/1024:.1f} MB")
            c4.write(f"{doc['chunk_count']} 切片")
            _cat_id = _kb_cat_map.get(doc["knowledge_base_id"])
            if _cat_id and _can_delete_cat(_cat_id) and c5.button("删除", key=f"del_{doc['id']}"):
                if delete(f"/documents/{doc['id']}"):
                    st.success("文档已删除")
                    st.rerun()

    # 失败文档
    if failed_docs:
        st.markdown("---")
        st.markdown("**❌ 处理失败的文档**")
        for doc in failed_docs:
            with st.container(border=True):
                c1, c2 = st.columns([6, 1])
                c1.markdown(f"**{doc['original_filename']}**")
                err = doc.get("error_message") or "未知错误"
                c1.caption(f"错误：{err[:120]}")
                _cat_id = _kb_cat_map.get(doc["knowledge_base_id"])
                if _cat_id and _can_delete_cat(_cat_id) and c2.button("删除", key=f"del_fail_{doc['id']}"):
                    if delete(f"/documents/{doc['id']}"):
                        st.rerun()

    st.caption(f"共 {len(docs)} 个文档（就绪 {len(ready_docs)}，处理中 {len(active_docs)}，失败 {len(failed_docs)}）")
