"""
DEFRAG 前端主入口
启动命令：streamlit run app.py --server.port 8501
"""
import streamlit as st
import sys
from pathlib import Path

# 确保 utils 模块可以被 pages 子目录导入
sys.path.insert(0, str(Path(__file__).parent))

st.set_page_config(
    page_title="DEFRAG 知识库",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded",
)

from utils.api_client import is_logged_in, current_user, post, put

# ---------------------------------------------------------------------------
# 登录界面
# ---------------------------------------------------------------------------

def _login_page():
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("## 📚 DEFRAG 企业知识库")
        st.markdown("---")
        with st.form("login_form"):
            email = st.text_input("邮箱", placeholder="admin@defrag.local")
            password = st.text_input("密码", type="password", placeholder="••••••••")
            submitted = st.form_submit_button("登录", use_container_width=True)

        if submitted:
            if not email or not password:
                st.error("请填写邮箱和密码")
                return
            result = post("/auth/login", {"email": email, "password": password})
            if result:
                st.session_state["token"] = result["access_token"]
                st.session_state["user"] = result["user"]
                st.success(f"欢迎回来，{result['user']['full_name']}！")
                st.rerun()


# ---------------------------------------------------------------------------
# 主界面
# ---------------------------------------------------------------------------

def _main_page():
    user = current_user()

    # 侧边栏
    with st.sidebar:
        st.markdown(f"**{user['full_name']}**")
        st.caption(f"角色：{_role_label(user['role'])}")
        st.divider()

        # LLM 状态提示
        try:
            import requests
            resp = requests.get("http://localhost:8080/api/v1/chat/health/llm", timeout=2)
            llm_status = resp.json() if resp.ok else {}
        except Exception:
            llm_status = {}

        if llm_status.get("status") == "ok":
            st.success(f"LLM 在线：{llm_status.get('current_model', '')}")
        elif llm_status.get("status") == "disabled":
            st.info("纯检索模式（LLM 未启用）")
        else:
            st.warning("LLM 离线")

        st.divider()
        with st.expander("修改我的密码"):
            with st.form("change_pwd_form"):
                old_pwd = st.text_input("当前密码", type="password")
                new_pwd = st.text_input("新密码", type="password")
                confirm_pwd = st.text_input("确认新密码", type="password")
                if st.form_submit_button("确认修改", use_container_width=True):
                    if not old_pwd or not new_pwd:
                        st.error("请填写完整")
                    elif new_pwd != confirm_pwd:
                        st.error("两次密码不一致")
                    elif len(new_pwd) < 6:
                        st.error("密码不能少于 6 位")
                    else:
                        # 先验证旧密码
                        check = post("/auth/login", {
                            "email": user["email"],
                            "password": old_pwd,
                        })
                        if check:
                            res = put(f"/users/{user['id']}", {"password": new_pwd})
                            if res:
                                st.success("密码修改成功")
                        else:
                            st.error("当前密码错误")

        if st.button("退出登录", use_container_width=True):
            st.session_state.clear()
            st.rerun()

    # 欢迎页内容
    st.markdown("## 欢迎使用 DEFRAG 企业知识库系统")
    st.markdown("""
    **使用左侧导航栏访问各功能模块：**

    | 页面 | 功能 |
    |------|------|
    | 💬 知识库问答 | 向知识库提问，获取 AI 辅助答案 |
    | 📚 知识库管理 | 创建/管理知识库分类与知识库 |
    | 📄 文档管理 | 上传、查看、删除文档 |
    | ⚙️ 管理后台 | 用户管理、权限配置、审计日志 |
    """)

    if llm_status.get("status") != "ok":
        st.info(
            "**当前为纯检索模式** — LLM 未启用，系统将直接返回最相关的文档片段。\n\n"
            "硬件就绪后，在 `backend/.env` 中设置 `LLM_ENABLED=true` 并拉取 Ollama 模型即可开启 AI 问答。",
            icon="ℹ️",
        )


def _role_label(role: str) -> str:
    mapping = {
        "super_admin": "超级管理员",
        "category_admin": "分类管理员",
        "member": "普通成员",
        "guest": "访客",
    }
    return mapping.get(role, role)


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------

if not is_logged_in():
    _login_page()
else:
    _main_page()
