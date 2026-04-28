"""
后端 API 客户端封装
统一处理认证头、错误提示、请求重试
"""
import streamlit as st
import requests
from typing import Any

API_BASE = "http://localhost:8080/api/v1"


def _headers() -> dict:
    token = st.session_state.get("token")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _handle_response(resp: requests.Response) -> Any:
    if resp.status_code == 401:
        st.session_state.clear()
        st.error("登录已过期，请重新登录")
        st.stop()
    if not resp.ok:
        try:
            detail = resp.json().get("detail", resp.text)
        except Exception:
            detail = resp.text
        st.error(f"请求失败（{resp.status_code}）：{detail}")
        return None
    if resp.status_code == 204:
        return True
    return resp.json()


def get(path: str, params: dict | None = None) -> Any:
    resp = requests.get(f"{API_BASE}{path}", headers=_headers(), params=params, timeout=30)
    return _handle_response(resp)


def post(path: str, data: dict | None = None, files=None, timeout: int = 120) -> Any:
    if files:
        resp = requests.post(f"{API_BASE}{path}", headers=_headers(), data=data, files=files, timeout=timeout)
    else:
        resp = requests.post(f"{API_BASE}{path}", headers=_headers(), json=data, timeout=timeout)
    return _handle_response(resp)


def put(path: str, data: dict) -> Any:
    resp = requests.put(f"{API_BASE}{path}", headers=_headers(), json=data, timeout=30)
    return _handle_response(resp)


def delete(path: str) -> Any:
    resp = requests.delete(f"{API_BASE}{path}", headers=_headers(), timeout=30)
    return _handle_response(resp)


def is_logged_in() -> bool:
    return bool(st.session_state.get("token"))


def current_user() -> dict | None:
    return st.session_state.get("user")


def current_role() -> str:
    u = current_user()
    return u.get("role", "guest") if u else "guest"


def require_login():
    if not is_logged_in():
        st.warning("请先登录")
        st.stop()
