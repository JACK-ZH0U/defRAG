from __future__ import annotations
"""
简单内存限速器：防止暴力破解登录接口
无需额外依赖，重启后计数器清零（可接受）
"""
import time
import threading
from collections import defaultdict
from fastapi import Request, HTTPException

# 全局存储：{ip: [timestamp, ...]}
_attempts: dict[str, list[float]] = defaultdict(list)
_lock = threading.Lock()

# 配置
_WINDOW_SECONDS = 300   # 5 分钟滑动窗口
_MAX_ATTEMPTS = 10      # 窗口内最多尝试次数


def login_rate_limit(request: Request) -> None:
    """
    FastAPI 依赖：检查客户端 IP 的登录频率。
    超出阈值时抛出 429 Too Many Requests。
    """
    ip = (request.client.host if request.client else "unknown") or "unknown"
    now = time.time()

    with _lock:
        # 清理窗口外的旧记录
        _attempts[ip] = [t for t in _attempts[ip] if now - t < _WINDOW_SECONDS]

        count = len(_attempts[ip])
        if count >= _MAX_ATTEMPTS:
            retry_after = int(_WINDOW_SECONDS - (now - _attempts[ip][0]))
            raise HTTPException(
                status_code=429,
                detail=f"登录尝试过于频繁，请 {_WINDOW_SECONDS // 60} 分钟后重试",
                headers={"Retry-After": str(max(retry_after, 1))},
            )

        _attempts[ip].append(now)


def clear_attempts(ip: str) -> None:
    """登录成功后清空该 IP 的计数（可选调用）"""
    with _lock:
        _attempts.pop(ip, None)
