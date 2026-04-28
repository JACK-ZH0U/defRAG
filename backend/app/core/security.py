from __future__ import annotations
"""
安全工具：密码哈希、JWT Token 生成/验证、字段对称加密
"""
import base64
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any
import bcrypt
from cryptography.fernet import Fernet, InvalidToken
from jose import JWTError, jwt
from app.config import get_settings

settings = get_settings()


# ---------------------------------------------------------------------------
# 字段对称加密（用于数据源密码等敏感字段）
# ---------------------------------------------------------------------------

def _get_fernet() -> Fernet:
    """从 SECRET_KEY 派生 Fernet 加密密钥（32 字节 base64-urlsafe）"""
    raw = get_settings().secret_key.encode("utf-8")
    key_bytes = hashlib.sha256(raw).digest()
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def encrypt_field(plaintext: str) -> str:
    """对字符串字段进行 Fernet 对称加密，返回 Base64 密文"""
    if not plaintext:
        return plaintext
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_field(ciphertext: str) -> str:
    """
    解密 Fernet 密文。
    若解密失败（如历史明文数据），原样返回并静默处理，
    调用方应随后重新加密并持久化。
    """
    if not ciphertext:
        return ciphertext
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except (InvalidToken, Exception):
        return ciphertext


def hash_password(plain: str) -> str:
    """对明文密码进行 bcrypt 哈希"""
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """验证明文密码与哈希值是否匹配"""
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def create_access_token(subject: str | int, extra: dict[str, Any] | None = None) -> str:
    """
    生成 JWT Access Token
    :param subject: 通常为 user.id
    :param extra:   附加到 payload 的额外字段（如 role）
    """
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    payload: dict[str, Any] = {"sub": str(subject), "exp": expire}
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    """
    解码并验证 JWT Token
    :raises JWTError: Token 无效或已过期
    """
    return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
