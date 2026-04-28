from __future__ import annotations
"""
LLM 服务模块 —— 支持双 Provider

Provider 选择由 .env 控制，无需修改代码：

  LLM_ENABLED=false              → 纯检索模式（降级响应）
  LLM_ENABLED=true
  LLM_PROVIDER=dashscope         → 阿里云通义千问（云端）
  LLM_PROVIDER=ollama            → 本地 Ollama（硬件就绪后使用）
"""
from dataclasses import dataclass
from loguru import logger
from app.config import get_settings

settings = get_settings()

# RAG Prompt 模板（中文优化）
_RAG_PROMPT_TEMPLATE = """你是一个企业知识库助手。请根据以下参考资料回答用户的问题。
如果参考资料中没有相关信息，请如实告知，不要编造答案。

参考资料：
{context}

用户问题：{question}

请用中文给出准确、简洁的回答："""


@dataclass
class LLMResponse:
    answer: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMService:
    """
    LLM 服务封装，根据 LLM_PROVIDER 自动路由到对应 provider。

    LLM_ENABLED=false  → _fallback_response()（不调用任何模型）
    LLM_PROVIDER=dashscope → _call_dashscope()（阿里云 OpenAI 兼容接口）
    LLM_PROVIDER=ollama    → _call_ollama()（本地 Ollama HTTP API）
    """

    def __init__(self):
        self.enabled = settings.llm_enabled
        self.provider = settings.llm_provider

    # ------------------------------------------------------------------
    # 公共接口
    # ------------------------------------------------------------------

    async def generate(self, question: str, context_chunks: list[dict]) -> LLMResponse:
        """
        RAG 问答入口
        :param question:       用户问题
        :param context_chunks: vector_store.search() 返回的切片列表
        :returns: LLMResponse
        """
        if not self.enabled:
            return self._fallback_response(question, context_chunks)

        context = self._build_context(context_chunks)
        prompt = _RAG_PROMPT_TEMPLATE.format(context=context, question=question)

        try:
            if self.provider == "dashscope":
                return await self._call_dashscope(prompt)
            elif self.provider == "ollama":
                return await self._call_ollama(prompt)
            else:
                raise ValueError(f"未知的 LLM_PROVIDER: {self.provider}")
        except Exception as e:
            logger.error(f"LLM 调用失败（provider={self.provider}），降级到检索结果：{e}")
            return self._fallback_response(question, context_chunks)

    # ------------------------------------------------------------------
    # DashScope —— 阿里云通义千问（OpenAI 兼容接口）
    # ------------------------------------------------------------------

    async def _call_dashscope(self, prompt: str) -> LLMResponse:
        """
        调用阿里云 DashScope OpenAI 兼容接口。

        前置条件：
          1. 在阿里云百炼控制台（https://bailian.console.aliyun.com/）创建 API Key
          2. 在 .env 中设置：
               DASHSCOPE_API_KEY=sk-xxxxxxxxxxxxxxxx
               DASHSCOPE_MODEL=qwen-turbo   # 免费额度最大
        """
        if not settings.dashscope_api_key:
            raise ValueError("DASHSCOPE_API_KEY 未配置，请在 .env 中添加")

        from openai import AsyncOpenAI

        client = AsyncOpenAI(
            api_key=settings.dashscope_api_key,
            base_url=settings.dashscope_base_url,
        )

        response = await client.chat.completions.create(
            model=settings.dashscope_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=settings.dashscope_temperature,
            max_tokens=settings.dashscope_max_tokens,
        )

        choice = response.choices[0]
        usage = response.usage or type("_U", (), {"prompt_tokens": 0, "completion_tokens": 0})()

        return LLMResponse(
            answer=choice.message.content.strip(),
            model=settings.dashscope_model,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
        )

    # ------------------------------------------------------------------
    # Ollama —— 本地模型（硬件就绪后使用）
    # ------------------------------------------------------------------

    async def _call_ollama(self, prompt: str) -> LLMResponse:
        """
        调用本地 Ollama HTTP API。

        前置条件：
          1. 安装 Ollama：https://ollama.com/download
          2. 拉取模型：ollama pull qwen2.5:7b
          3. 在 .env 中设置：
               LLM_PROVIDER=ollama
               OLLAMA_MODEL=qwen2.5:7b
        """
        import httpx

        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{settings.ollama_base_url}/api/generate",
                json={
                    "model": settings.ollama_model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "num_ctx": settings.ollama_context_length,
                        "temperature": settings.ollama_temperature,
                        "top_p": settings.ollama_top_p,
                    },
                },
            )
            response.raise_for_status()
            data = response.json()
            return LLMResponse(
                answer=data["response"].strip(),
                model=settings.ollama_model,
                prompt_tokens=data.get("prompt_eval_count", 0),
                completion_tokens=data.get("eval_count", 0),
            )

    # ------------------------------------------------------------------
    # 降级模式（LLM 未启用或调用失败时）
    # ------------------------------------------------------------------

    @staticmethod
    def _fallback_response(question: str, chunks: list[dict]) -> LLMResponse:
        """将检索到的文档片段格式化后直接返回，不调用任何模型。"""
        if not chunks:
            answer = (
                "未在知识库中找到与您问题相关的内容。\n\n"
                "提示：当前系统处于纯检索模式（LLM 未启用），"
                "请确认知识库中已上传相关文档，或调整搜索关键词。"
            )
        else:
            lines = [f"为您找到 {len(chunks)} 条相关内容（纯检索模式，LLM 未启用）：\n"]
            for i, chunk in enumerate(chunks, start=1):
                meta = chunk.get("metadata", {})
                filename = meta.get("source_filename", "未知文件")
                score = chunk.get("score", 0)
                content = chunk["content"][:300].replace("\n", " ")
                lines.append(f"[{i}] 来源：{filename}（相关度：{score:.2%}）")
                lines.append(f"    {content}...")
                lines.append("")
            lines.append("─" * 40)
            lines.append("提示：在 .env 中设置 LLM_ENABLED=true 以启用 AI 智能问答。")
            answer = "\n".join(lines)

        return LLMResponse(answer=answer, model="fallback-retrieval-only")

    # ------------------------------------------------------------------
    # 工具方法
    # ------------------------------------------------------------------

    @staticmethod
    def _build_context(chunks: list[dict], max_length: int = 3000) -> str:
        """将检索到的切片拼接为 Prompt 上下文"""
        parts = []
        total_len = 0
        for i, chunk in enumerate(chunks, start=1):
            meta = chunk.get("metadata", {})
            filename = meta.get("source_filename", "未知")
            content = chunk["content"]
            part = f"[文档 {i} - {filename}]\n{content}"
            if total_len + len(part) > max_length:
                break
            parts.append(part)
            total_len += len(part)
        return "\n\n".join(parts)

    async def check_llm_health(self) -> dict:
        """检查当前 LLM provider 可用性"""
        if not self.enabled:
            return {"status": "disabled", "message": "LLM_ENABLED=false，LLM 服务未启用"}

        if self.provider == "dashscope":
            if not settings.dashscope_api_key:
                return {"status": "error", "message": "DASHSCOPE_API_KEY 未配置"}
            return {
                "status": "ok",
                "provider": "dashscope",
                "model": settings.dashscope_model,
                "base_url": settings.dashscope_base_url,
            }

        if self.provider == "ollama":
            try:
                import httpx
                async with httpx.AsyncClient(timeout=5) as client:
                    resp = await client.get(f"{settings.ollama_base_url}/api/tags")
                    resp.raise_for_status()
                    models = [m["name"] for m in resp.json().get("models", [])]
                    return {
                        "status": "ok",
                        "provider": "ollama",
                        "base_url": settings.ollama_base_url,
                        "current_model": settings.ollama_model,
                        "available_models": models,
                    }
            except Exception as e:
                return {
                    "status": "error",
                    "provider": "ollama",
                    "message": str(e),
                    "hint": f"请确认 Ollama 已启动并监听 {settings.ollama_base_url}",
                }

        return {"status": "error", "message": f"未知的 LLM_PROVIDER: {self.provider}"}

    # 保持旧接口名兼容（如有其他地方调用 check_ollama_health）
    async def check_ollama_health(self) -> dict:
        return await self.check_llm_health()


# 全局单例
llm_service = LLMService()
