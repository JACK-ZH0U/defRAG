"""
管理后台页面（仅超级管理员）
功能：用户管理、权限配置、审计日志
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
from utils.api_client import require_login, get, post, put, delete, current_role

st.set_page_config(page_title="管理后台 - DEFRAG", layout="wide")
require_login()

role = current_role()
if role != "super_admin":
    st.error("此页面仅超级管理员可访问")
    st.stop()

st.title("⚙️ 管理后台")

tab_users, tab_cats, tab_perms, tab_logs = st.tabs(["用户管理", "分类管理", "权限配置", "审计日志"])

# ---------------------------------------------------------------------------
# Tab 1: 用户管理
# ---------------------------------------------------------------------------
with tab_users:
    st.subheader("用户列表")

    ROLE_LABELS = {
        "super_admin": "超级管理员",
        "category_admin": "分类管理员",
        "member": "普通成员",
        "guest": "访客",
    }

    users = get("/users/") or []

    # 获取所有分类，提取部门列表供选择（department 现为 list[str]）
    _all_cats = get("/categories/") or []
    _dept_set = sorted({d for c in _all_cats for d in (c.get("department") or []) if d})
    _dept_options = ["（无部门）"] + _dept_set + ["── 手动输入新部门 ──"]

    # 新建用户
    with st.expander("新建用户", expanded=False):
        with st.form("create_user"):
            u1, u2 = st.columns(2)
            email    = u1.text_input("邮箱*")
            emp_id   = u2.text_input("工号（可选）")
            full_name = u1.text_input("姓名*")
            password = u2.text_input("密码*", type="password")
            r1, r2 = st.columns(2)
            new_role = r1.selectbox("角色", options=list(ROLE_LABELS.keys()),
                                    index=2,  # 默认 member
                                    format_func=lambda r: ROLE_LABELS[r])
            dept_sel = r2.selectbox("所属部门", options=_dept_options)
            dept_manual = ""
            if dept_sel == "── 手动输入新部门 ──":
                dept_manual = st.text_input("输入部门名称*")
            if st.form_submit_button("创建"):
                if email and full_name and password:
                    dept_val = (dept_manual.strip() if dept_sel == "── 手动输入新部门 ──"
                                else (None if dept_sel == "（无部门）" else dept_sel))
                    res = post("/auth/register", {
                        "email": email,
                        "employee_id": emp_id or None,
                        "full_name": full_name,
                        "password": password,
                        "role": new_role,
                        "department": dept_val,
                    })
                    if res:
                        st.success(f"用户 {full_name} 创建成功")
                        st.rerun()

    # 用户列表
    for user in users:
        with st.container(border=True):
            c1, c2, c3, c4 = st.columns([3, 2, 2, 3])
            c1.markdown(f"**{user['full_name']}**")
            c1.caption(user["email"])
            dept_display = user.get("department") or "—"
            c2.write(ROLE_LABELS.get(user["role"], user["role"]))
            c2.caption(f"部门：{dept_display}")
            c3.write("✅ 激活" if user["is_active"] else "⛔ 停用")

            with c4:
                col_a, col_b, col_c, col_d = st.columns(4)
                btn_label = "停用" if user["is_active"] else "激活"
                if col_a.button(btn_label, key=f"toggle_{user['id']}"):
                    put(f"/users/{user['id']}", {"is_active": not user["is_active"]})
                    st.rerun()
                if col_b.button("改密", key=f"pwd_btn_{user['id']}"):
                    st.session_state[f"show_pwd_{user['id']}"] = not st.session_state.get(f"show_pwd_{user['id']}", False)
                    st.rerun()
                if col_c.button("改部门", key=f"dept_btn_{user['id']}"):
                    st.session_state[f"show_dept_{user['id']}"] = not st.session_state.get(f"show_dept_{user['id']}", False)
                    st.rerun()
                if col_d.button("删除", key=f"del_user_{user['id']}"):
                    if delete(f"/users/{user['id']}"):
                        st.success("用户已删除")
                        st.rerun()

            # 修改密码折叠表单
            if st.session_state.get(f"show_pwd_{user['id']}"):
                with st.form(key=f"pwd_form_{user['id']}"):
                    st.caption(f"为 {user['full_name']} 设置新密码")
                    new_pwd = st.text_input("新密码", type="password", key=f"pwd_input_{user['id']}")
                    confirm_pwd = st.text_input("确认新密码", type="password", key=f"pwd_confirm_{user['id']}")
                    col_ok, col_cancel = st.columns(2)
                    submitted = col_ok.form_submit_button("确认修改", use_container_width=True)
                    cancelled = col_cancel.form_submit_button("取消", use_container_width=True)
                    if submitted:
                        if not new_pwd:
                            st.error("密码不能为空")
                        elif new_pwd != confirm_pwd:
                            st.error("两次输入的密码不一致")
                        elif len(new_pwd) < 6:
                            st.error("密码长度不能少于 6 位")
                        else:
                            res = put(f"/users/{user['id']}", {"password": new_pwd})
                            if res:
                                st.success("密码修改成功")
                                st.session_state.pop(f"show_pwd_{user['id']}", None)
                                st.rerun()
                    if cancelled:
                        st.session_state.pop(f"show_pwd_{user['id']}", None)
                        st.rerun()

            # 修改部门折叠表单
            if st.session_state.get(f"show_dept_{user['id']}"):
                with st.form(key=f"dept_form_{user['id']}"):
                    st.caption(f"修改 {user['full_name']} 的部门")
                    cur_dept = user.get("department") or ""
                    new_dept = st.text_input("部门名称（留空表示无部门）",
                                             value=cur_dept,
                                             key=f"dept_input_{user['id']}")
                    col_ok2, col_cancel2 = st.columns(2)
                    submitted2 = col_ok2.form_submit_button("确认修改", use_container_width=True)
                    cancelled2 = col_cancel2.form_submit_button("取消", use_container_width=True)
                    if submitted2:
                        res = put(f"/users/{user['id']}", {"department": new_dept.strip() or None})
                        if res:
                            st.success("部门已更新")
                            st.session_state.pop(f"show_dept_{user['id']}", None)
                            st.rerun()
                    if cancelled2:
                        st.session_state.pop(f"show_dept_{user['id']}", None)
                        st.rerun()

# ---------------------------------------------------------------------------
# Tab 分类管理（新增）
# ---------------------------------------------------------------------------
with tab_cats:
    st.subheader("分类管理")
    st.caption("分类绑定部门后，这些部门的所有成员自动获得只读权限；勾选「公开」则所有人可见")

    _cats = get("/categories/") or []
    # 收集所有已知部门（来自现有分类），供多选下拉使用
    _all_known_depts = sorted({d for c in _cats for d in (c.get("department") or []) if d})

    # 新建分类
    with st.expander("新建分类", expanded=False):
        with st.form("create_cat"):
            cat_name = st.text_input("分类名称*")
            cat_depts = st.multiselect(
                "可访问部门（可多选，留空则不自动授权）",
                options=_all_known_depts,
                help="选择后，这些部门的用户自动获得只读权限",
            )
            cat_new_dept = st.text_input(
                "添加新部门（不在列表中时输入，多个用逗号分隔）",
                placeholder="如：品质部,生产部",
            )
            cat_desc = st.text_input("描述（可选）")
            cat_pub  = st.checkbox("公开（所有登录用户均可访问）", value=False)
            if st.form_submit_button("创建分类"):
                if cat_name:
                    extra = [d.strip() for d in cat_new_dept.split(",") if d.strip()]
                    final_depts = list(dict.fromkeys(cat_depts + extra))  # 去重保序
                    res = post("/categories/", {
                        "name": cat_name,
                        "description": cat_desc or None,
                        "is_public": cat_pub,
                        "department": final_depts,
                    })
                    if res:
                        st.success(f"分类「{cat_name}」创建成功")
                        st.rerun()
                else:
                    st.error("分类名称不能为空")

    st.divider()

    # 分类列表
    if not _cats:
        st.info("暂无分类")
    else:
        _hdr = st.columns([3, 3, 2, 2, 2])
        for col, h in zip(_hdr, ["分类名称", "可访问部门", "公开", "知识库数", "操作"]):
            col.markdown(f"**{h}**")
        st.divider()
        for cat in _cats:
            row = st.columns([3, 3, 2, 2, 2])
            row[0].write(cat["name"])
            depts = cat.get("department") or []
            row[1].write("、".join(depts) if depts else "—")
            row[2].write("是" if cat["is_public"] else "否")
            row[3].write(cat.get("knowledge_base_count", 0))
            if row[4].button("编辑", key=f"edit_cat_{cat['id']}"):
                st.session_state[f"edit_cat_{cat['id']}"] = not st.session_state.get(f"edit_cat_{cat['id']}", False)
                st.rerun()

            if st.session_state.get(f"edit_cat_{cat['id']}"):
                with st.form(key=f"cat_edit_form_{cat['id']}"):
                    new_cat_name = st.text_input("名称", value=cat["name"])
                    cur_depts = cat.get("department") or []
                    # 已有部门 + 其他分类的部门 合并为候选项
                    edit_dept_options = sorted(set(_all_known_depts) | set(cur_depts))
                    new_cat_depts = st.multiselect(
                        "可访问部门（可多选）",
                        options=edit_dept_options,
                        default=cur_depts,
                    )
                    new_cat_extra = st.text_input(
                        "添加新部门（不在列表中时输入，多个用逗号分隔）",
                        placeholder="如：品质部,生产部",
                    )
                    new_cat_desc = st.text_input("描述", value=cat.get("description") or "")
                    new_cat_pub  = st.checkbox("公开", value=cat["is_public"])
                    sc1, sc2, sc3 = st.columns(3)
                    if sc1.form_submit_button("保存", use_container_width=True):
                        extra2 = [d.strip() for d in new_cat_extra.split(",") if d.strip()]
                        final2 = list(dict.fromkeys(new_cat_depts + extra2))
                        put(f"/categories/{cat['id']}", {
                            "name": new_cat_name,
                            "description": new_cat_desc or None,
                            "is_public": new_cat_pub,
                            "department": final2,
                        })
                        st.session_state.pop(f"edit_cat_{cat['id']}", None)
                        st.rerun()
                    if sc2.form_submit_button("取消", use_container_width=True):
                        st.session_state.pop(f"edit_cat_{cat['id']}", None)
                        st.rerun()
                    if sc3.form_submit_button("删除分类", use_container_width=True):
                        delete(f"/categories/{cat['id']}")
                        st.session_state.pop(f"edit_cat_{cat['id']}", None)
                        st.rerun()

# ---------------------------------------------------------------------------
# Tab 4: 权限配置（手动精细授权）
# ---------------------------------------------------------------------------
with tab_perms:
    st.subheader("分类权限配置")
    st.caption("为用户配置特定分类的访问权限（超级管理员自动拥有所有权限）")

    cats = get("/categories/") or []
    users_all = get("/users/") or []

    user_options = {f"{u['full_name']} ({u['email']})": u["id"] for u in users_all
                    if u["role"] != "super_admin"}
    cat_options = {c["name"]: c["id"] for c in cats}

    # ── 授权表单 ──────────────────────────────────────────────
    with st.expander("授权 / 修改权限", expanded=True):
        if not user_options:
            st.info("暂无可配置权限的用户（超级管理员自动拥有所有权限）")
        elif not cat_options:
            st.info("暂无分类，请先在「知识库管理」中创建分类")
        else:
            with st.form("grant_perm"):
                p1, p2 = st.columns(2)
                sel_user = p1.selectbox("选择用户", options=list(user_options.keys()))
                sel_cat = p2.selectbox("选择分类", options=list(cat_options.keys()))

                pp1, pp2, pp3, pp4 = st.columns(4)
                can_read   = pp1.checkbox("读取（问答）", value=True)
                can_write  = pp2.checkbox("写入（上传）")
                can_delete = pp3.checkbox("删除文档")
                can_manage = pp4.checkbox("管理知识库")

                if st.form_submit_button("保存权限", use_container_width=True):
                    uid = user_options[sel_user]
                    cid = cat_options[sel_cat]
                    import requests as _req
                    token = st.session_state.get("token", "")
                    r = _req.post(
                        f"http://localhost:8080/api/v1/categories/{cid}/permissions",
                        headers={"Authorization": f"Bearer {token}"},
                        params={
                            "user_id": uid,
                            "can_read": can_read,
                            "can_write": can_write,
                            "can_delete": can_delete,
                            "can_manage": can_manage,
                        },
                        timeout=15,
                    )
                    if r.ok:
                        st.success("权限已保存")
                        st.rerun()
                    else:
                        try:
                            st.error(r.json().get("detail", "保存失败"))
                        except Exception:
                            st.error("保存失败")

    # ── 已有权限列表 ──────────────────────────────────────────
    st.divider()
    st.markdown("**已配置的权限**")

    PERM_ICON = {True: "✅", False: "—"}

    all_perms = get("/categories/permissions/all") or []

    # 按分类分组展示
    view_mode = st.radio("查看方式", ["按分类", "按用户"], horizontal=True, label_visibility="collapsed")

    if not all_perms:
        st.info("暂无已配置的权限记录")
    elif view_mode == "按分类":
        from collections import defaultdict
        by_cat: dict = defaultdict(list)
        for p in all_perms:
            by_cat[p["category_name"]].append(p)

        for cat_name, perms in sorted(by_cat.items()):
            with st.expander(f"📁 {cat_name}（{len(perms)} 人）", expanded=False):
                header = st.columns([3, 2, 1, 1, 1, 1, 1])
                header[0].markdown("**用户**")
                header[1].markdown("**邮箱**")
                header[2].markdown("**读取**")
                header[3].markdown("**上传**")
                header[4].markdown("**删除**")
                header[5].markdown("**管理**")
                header[6].markdown("**操作**")
                for p in perms:
                    row = st.columns([3, 2, 1, 1, 1, 1, 1])
                    row[0].write(p["user_name"])
                    row[1].caption(p["user_email"])
                    row[2].write(PERM_ICON[p["can_read"]])
                    row[3].write(PERM_ICON[p["can_write"]])
                    row[4].write(PERM_ICON[p["can_delete"]])
                    row[5].write(PERM_ICON[p["can_manage"]])
                    if row[6].button("撤销", key=f"rev_{p['category_id']}_{p['user_id']}"):
                        if delete(f"/categories/{p['category_id']}/permissions/{p['user_id']}"):
                            st.success(f"已撤销 {p['user_name']} 对 {cat_name} 的权限")
                            st.rerun()
    else:
        from collections import defaultdict
        by_user: dict = defaultdict(list)
        for p in all_perms:
            by_user[p["user_name"]].append(p)

        for user_name, perms in sorted(by_user.items()):
            with st.expander(f"👤 {user_name}（{len(perms)} 个分类）", expanded=False):
                header = st.columns([3, 1, 1, 1, 1, 1])
                header[0].markdown("**分类**")
                header[1].markdown("**读取**")
                header[2].markdown("**上传**")
                header[3].markdown("**删除**")
                header[4].markdown("**管理**")
                header[5].markdown("**操作**")
                for p in perms:
                    row = st.columns([3, 1, 1, 1, 1, 1])
                    row[0].write(p["category_name"])
                    row[1].write(PERM_ICON[p["can_read"]])
                    row[2].write(PERM_ICON[p["can_write"]])
                    row[3].write(PERM_ICON[p["can_delete"]])
                    row[4].write(PERM_ICON[p["can_manage"]])
                    if row[5].button("撤销", key=f"rev2_{p['category_id']}_{p['user_id']}"):
                        if delete(f"/categories/{p['category_id']}/permissions/{p['user_id']}"):
                            st.success(f"已撤销 {user_name} 对 {p['category_name']} 的权限")
                            st.rerun()

# ---------------------------------------------------------------------------
# Tab 5: 审计日志
# ---------------------------------------------------------------------------
with tab_logs:
    st.subheader("审计日志")

    # 这里直接调用后端（audit 日志暂用 admin 接口代替，可后续添加专属路由）
    st.info("审计日志 API 端点：GET /api/v1/audit-logs（待实现，见 audit_service.py）")
    st.markdown("""
    已实现的审计记录事件：
    - `login` — 用户登录
    - `upload_document` — 上传文档
    - `delete_document` — 删除文档
    - `create_kb` — 创建知识库
    - `delete_kb` — 删除知识库
    - `create_category` — 创建分类
    - `delete_category` — 删除分类
    - `chat_query` — 问答查询

    审计日志存储在 SQLite/PostgreSQL 的 `audit_logs` 表中，可直接查询或后续添加专属前端页面。
    """)
