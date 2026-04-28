"""
知识库管理页面
分类管理员及以上可使用
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
from utils.api_client import require_login, get, post, put, delete, current_role

st.set_page_config(page_title="知识库管理 - DEFRAG", layout="wide")
require_login()

role = current_role()
is_admin = role in ("super_admin", "category_admin")

st.title("📚 知识库管理")

if not is_admin:
    st.warning("您没有管理权限，仅可查看知识库列表")

# ---------------------------------------------------------------------------
# 分类管理（仅超级管理员）
# ---------------------------------------------------------------------------
st.subheader("分类管理")

cats = get("/categories/") or []

# 收集所有已知部门
_known_depts = sorted({d for c in cats for d in (c.get("department") or []) if d})

if role == "super_admin":
    with st.expander("新建分类", expanded=False):
        with st.form("create_cat"):
            name = st.text_input("分类名称*")
            new_depts = st.multiselect(
                "可访问部门（可多选，留空则不自动授权）",
                options=_known_depts,
                help="选择后，这些部门的用户自动获得只读权限",
            )
            new_dept_extra = st.text_input(
                "添加新部门（不在列表中时输入，多个用逗号分隔）",
                placeholder="如：品质部,生产部",
            )
            desc      = st.text_area("描述", height=60)
            is_public = st.checkbox("公开（所有登录用户均可访问，适合公司公共知识库）")
            if st.form_submit_button("创建"):
                if name:
                    extra = [d.strip() for d in new_dept_extra.split(",") if d.strip()]
                    final_depts = list(dict.fromkeys(new_depts + extra))
                    res = post("/categories/", {
                        "name": name,
                        "description": desc or None,
                        "is_public": is_public,
                        "department": final_depts,
                    })
                    if res:
                        st.success(f"分类「{name}」创建成功")
                        st.rerun()

# 分类表格
if cats:
    cols = st.columns([3, 3, 3, 2, 2])
    for col, h in zip(cols, ["分类名称", "可访问部门", "描述", "公开", "操作"]):
        col.markdown(f"**{h}**")
    st.divider()
    for cat in cats:
        c1, c2, c3, c4, c5 = st.columns([3, 3, 3, 2, 2])
        c1.write(cat["name"])
        depts = cat.get("department") or []
        c2.write("、".join(depts) if depts else "—")
        c3.write(cat.get("description") or "—")
        c4.write("公开" if cat["is_public"] else "私有")
        if role == "super_admin":
            col_edit, col_del = c5.columns(2)
            if col_edit.button("编辑", key=f"edit_cat_{cat['id']}"):
                st.session_state["editing_cat"] = cat["id"]
                st.rerun()
            if col_del.button("删除", key=f"del_cat_{cat['id']}"):
                if delete(f"/categories/{cat['id']}"):
                    st.success("分类已删除")
                    st.rerun()

        # 编辑表单（行内展开）
        if role == "super_admin" and st.session_state.get("editing_cat") == cat["id"]:
            with st.form(key=f"cat_edit_{cat['id']}"):
                st.caption(f"编辑分类：{cat['name']}")
                new_name = st.text_input("名称", value=cat["name"])
                cur_depts = cat.get("department") or []
                edit_opts = sorted(set(_known_depts) | set(cur_depts))
                new_dept_sel = st.multiselect(
                    "可访问部门（可多选）",
                    options=edit_opts,
                    default=cur_depts,
                )
                new_dept_extra2 = st.text_input(
                    "添加新部门（不在列表中时输入，多个用逗号分隔）",
                    placeholder="如：品质部,生产部",
                )
                new_desc = st.text_input("描述", value=cat.get("description") or "")
                new_pub  = st.checkbox("公开", value=cat["is_public"])
                s1, s2 = st.columns(2)
                if s1.form_submit_button("保存", use_container_width=True):
                    extra2 = [d.strip() for d in new_dept_extra2.split(",") if d.strip()]
                    final2 = list(dict.fromkeys(new_dept_sel + extra2))
                    put(f"/categories/{cat['id']}", {
                        "name": new_name,
                        "description": new_desc or None,
                        "is_public": new_pub,
                        "department": final2,
                    })
                    st.session_state.pop("editing_cat", None)
                    st.rerun()
                if s2.form_submit_button("取消", use_container_width=True):
                    st.session_state.pop("editing_cat", None)
                    st.rerun()
else:
    st.info("暂无分类，请超级管理员创建")

st.divider()

# ---------------------------------------------------------------------------
# 知识库管理
# ---------------------------------------------------------------------------
st.subheader("知识库管理")

kbs = get("/knowledge-bases/") or []

if is_admin:
    with st.expander("新建知识库", expanded=False):
        if not cats:
            st.warning("请先创建分类，再新建知识库")
        else:
            with st.form("create_kb"):
                kb_name = st.text_input("知识库名称*")
                kb_desc = st.text_area("描述", height=80)
                cat_options = {c["name"]: c["id"] for c in cats}
                selected_cat = st.selectbox("所属分类*", options=list(cat_options.keys()))
                if st.form_submit_button("创建"):
                    if kb_name and selected_cat:
                        res = post("/knowledge-bases/", {
                            "name": kb_name,
                            "description": kb_desc,
                            "category_id": cat_options[selected_cat],
                        })
                        if res:
                            st.success(f"知识库 '{kb_name}' 创建成功")
                            st.rerun()

# 知识库列表
cat_map = {c["id"]: c["name"] for c in cats}
if kbs:
    for kb in kbs:
        with st.container(border=True):
            c1, c2, c3 = st.columns([4, 3, 2])
            c1.markdown(f"**{kb['name']}**")
            c1.caption(f"分类：{cat_map.get(kb['category_id'], '?')} | 文档数：{kb['document_count']}")
            c2.write(kb.get("description") or "")
            if is_admin and c3.button("删除知识库", key=f"del_kb_{kb['id']}"):
                if delete(f"/knowledge-bases/{kb['id']}"):
                    st.success("知识库已删除")
                    st.rerun()
else:
    st.info("暂无知识库")
