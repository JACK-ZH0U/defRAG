# DEFRAG — 企业级 RAG 知识库系统

基于 FastAPI + ChromaDB + Streamlit 构建的企业内部知识检索与问答系统。

## 快速启动（本地开发）

### 1. 配置环境变量

```bash
cd backend
cp .env.example .env
# 按需修改 .env（默认配置可直接使用）
```

### 2. 安装后端依赖

```bash
cd backend
pip install -r requirements.txt
```

### 3. 启动后端

```bash
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8080
```

首次启动会自动创建数据库表和默认管理员账号：
- **邮箱**：`admin@defrag.local`
- **密码**：`admin123456`（请立即修改！）

API 文档：http://localhost:8080/docs

### 4. 启动前端

```bash
cd frontend
pip install -r requirements.txt
streamlit run app.py --server.port 8501
```

前端地址：http://localhost:8501
http://localhost:8080
外部访问：http://192.168.1.20:8080
---

## Docker 部署

```bash
# 复制并配置环境变量
cp backend/.env.example backend/.env

# 构建并启动
docker compose up -d

# 查看日志
docker compose logs -f backend
```

---

## LLM 接入（硬件就绪后）

1. 安装 Ollama：https://ollama.com/download
2. 拉取模型：
   ```bash
   ollama pull qwen2.5:7b      # 中文推荐
   # 或
   ollama pull llama3.1:8b
   ollama pull deepseek-r1:7b
   ```
3. 修改 `backend/.env`：
   ```env
   LLM_ENABLED=true
   OLLAMA_MODEL=qwen2.5:7b
   OLLAMA_BASE_URL=http://localhost:11434
   ```
4. 重启后端，前端将自动切换为 AI 问答模式

---

## 项目结构

```
defRAG/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 应用入口
│   │   ├── config.py            # 配置管理（pydantic-settings）
│   │   ├── database.py          # SQLAlchemy 数据库连接
│   │   ├── models/              # ORM 模型
│   │   │   ├── user.py          # 用户（RBAC 角色）
│   │   │   ├── category.py      # 知识库分类
│   │   │   ├── knowledge_base.py
│   │   │   ├── document.py      # 文档元数据
│   │   │   ├── audit_log.py     # 审计日志
│   │   │   └── permission.py    # 用户-分类权限
│   │   ├── schemas/             # Pydantic 请求/响应模型
│   │   ├── core/
│   │   │   ├── auth.py          # JWT 认证 + RBAC 依赖
│   │   │   └── security.py      # 密码哈希 + Token 生成
│   │   ├── services/
│   │   │   ├── document_loader.py  # 文档解析 + 文本分块
│   │   │   ├── vector_store.py     # ChromaDB 向量化与检索
│   │   │   ├── llm_service.py      # Ollama 调用（含降级逻辑）
│   │   │   └── audit_service.py    # 审计日志写入
│   │   └── api/
│   │       ├── auth_router.py
│   │       ├── category_router.py
│   │       ├── knowledge_base_router.py
│   │       ├── document_router.py
│   │       ├── chat_router.py
│   │       └── user_router.py
│   ├── .env.example
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── app.py                   # Streamlit 主页（登录）
│   ├── pages/
│   │   ├── 1_💬_Chat.py         # 知识库问答
│   │   ├── 2_📚_KnowledgeBase.py
│   │   ├── 3_📄_Documents.py    # 文档上传/管理
│   │   └── 4_⚙️_Admin.py        # 用户管理/权限/日志
│   └── utils/api_client.py      # HTTP 请求封装
└── docker-compose.yml
```

## 角色权限说明

| 角色 | 问答检索 | 上传文档 | 删除文档 | 管理知识库 | 用户管理 |
|------|---------|---------|---------|-----------|---------|
| 超级管理员 | ✅ | ✅ | ✅ | ✅ | ✅ |
| 分类管理员 | ✅ | ✅（授权分类）| ✅ | ✅ | ✗ |
| 普通成员 | ✅（授权分类）| ✗ | ✗ | ✗ | ✗ |
| 访客 | ✅（公开分类）| ✗ | ✗ | ✗ | ✗ |
