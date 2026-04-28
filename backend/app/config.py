from __future__ import annotations
"""
应用配置模块
使用 pydantic-settings 从环境变量（.env 文件）加载所有配置项
"""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator
from typing import Literal

_DEFAULT_SECRET = "dev-secret-key-please-change"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # 应用基础
    app_name: str = "DEFRAG"
    app_env: Literal["development", "production"] = "development"
    secret_key: str = _DEFAULT_SECRET
    access_token_expire_minutes: int = 480

    # CORS 白名单（逗号分隔字符串，生产环境必须显式设置）
    # 示例：ALLOWED_ORIGINS=https://your-domain.com,https://admin.your-domain.com
    allowed_origins: str = "http://localhost:8080,http://localhost:3000,http://127.0.0.1:8080"

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    # 数据库
    database_url: str = "sqlite:///./defrag.db"

    # ChromaDB
    chroma_host: str = "localhost"
    chroma_port: int = 8000
    chroma_persist_dir: str = "./chroma_db"
    chroma_mode: Literal["local", "http"] = "local"

    # 嵌入模型
    embedding_model: str = "BAAI/bge-m3"
    embedding_device: str = "cpu"

    # LLM 通用开关
    llm_enabled: bool = False       # False=纯检索模式，True=启用 LLM 问答
    llm_provider: Literal["ollama", "dashscope"] = "ollama"  # ollama | dashscope

    # Ollama（本地）
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_context_length: int = 4096
    ollama_temperature: float = 0.7
    ollama_top_p: float = 0.9

    # 阿里云 DashScope（云端，OpenAI 兼容接口）
    dashscope_api_key: str = ""
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    dashscope_model: str = "qwen-turbo"   # qwen-turbo | qwen-plus | qwen-max
    dashscope_temperature: float = 0.7
    dashscope_max_tokens: int = 2048

    # 文档处理
    upload_dir: str = "./uploads"
    max_file_size_mb: int = 50
    chunk_size: int = 512
    chunk_overlap: int = 50

    # RAG 检索
    retrieval_top_k: int = 5

    # 日志
    log_level: str = "INFO"
    log_file: str = "./logs/defrag.log"

    # HuggingFace 离线模式（1=不联网检查更新，国内无 VPN 时使用）
    hf_hub_offline: int = 0
    transformers_offline: int = 0

    @field_validator("database_url")
    @classmethod
    def validate_db_url(cls, v: str) -> str:
        if not v.startswith(("sqlite", "postgresql", "postgres")):
            raise ValueError("DATABASE_URL 必须以 sqlite 或 postgresql 开头")
        return v

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """返回单例配置对象（进程内缓存）"""
    return Settings()
