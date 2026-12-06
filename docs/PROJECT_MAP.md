# 项目全景图：流程 → 功能 → 文件

> 用途：自己复习、面试前速查。先看"一句话主线"，再按流程找文件。

## 一句话主线

**诊断 → 服务 → 行动 → 记忆 → 平台 → 代码修复 → 会话/异步/UI。**
每一版都复用前一版的地基，不是七个独立 demo。

```
V1 日志诊断 CLI
   ↓ 复用 LLM/Schema/日志/配置
V2 FastAPI 诊断服务
   ↓ 复用诊断能力 + 新增工具/图
V3 环境自愈 Agent（手写 ReAct → LangGraph）
   ↓ 复用 Agent + 新增向量记忆
V4 长期记忆 RAG（pgvector）
   ↓ 复用记忆 + 新增用例执行/修复编排
V4.5 测试平台 + 修复闭环
   ↓ 新增代码工具
V4.6 代码修复（沙箱）
   ↓ 新增会话/上下文
V4.7 会话管理
   ↓ 新增 API/异步/UI/打包
V4.8 平台 API + 本地异步 + UI + exe
```

---

## 核心流程 1：日志诊断（V1/V2）

**触发**：pytest 失败，或上传 JUnit XML。

```
pytest → error.log / JUnit XML
   → parser 提取 FailureCase
   → prompt（可带历史案例）
   → LLM 诊断
   → DiagnosisResult（Pydantic 校验）
   → 终端/JSON/前端
```

| 文件 | 作用 |
|---|---|
| `tests/fault_injection/test_sample.py` | 故意失败的测试（制造原料） |
| `src/test_ops_agent/analyze.py` | V1 CLI 入口 |
| `src/test_ops_agent/api/parser.py` | JUnit XML → FailureCase |
| `src/test_ops_agent/api/routes.py` | `/diagnose`、`/health`、`/health/db` |
| `src/test_ops_agent/static/index.html` | 诊断页前端 |
| `src/test_ops_agent/llm.py` | httpx 直连协议 + tenacity 选择性重试 |
| `src/test_ops_agent/models.py` | `DiagnosisResult` 数据契约 |
| `src/test_ops_agent/prompts.py` | 诊断/Agent 提示词 |

**关键设计**：4xx 不重试、指数退避、Schema 强校验、上传大小限制、单例客户端。

---

## 核心流程 2：环境自愈 Agent（V3）

**触发**：容器故障 / 问题描述。

```
问题
 → agent 节点（LLM 原生 Function Calling）
 → tools 节点（Docker：status/logs/restart/finish）
 → verify 节点（代码事实核查）
 → persist 节点（验证通过才沉淀）
 → END
```

| 文件 | 作用 |
|---|---|
| `agent/tool_registry.py` | 工具注册表（JSON Schema 唯一事实来源） |
| `agent/tools.py` | Docker 工具 + 容器状态验证器 |
| `agent/contracts.py` | `FinishPayload` |
| `agent/graph.py` | V3 演示版 LangGraph（container 验证） |
| `agent/reactloop.py` | 手写 ReAct（教学对照） |
| `memory/autowrite.py` | 验证成功后的案例沉淀 |
| `scripts/run_demo_v3.py` | 五幕剧：故障注入 → 自愈 → MTTR |

**关键设计**：`finish` 不等于成功；验证是代码做的事实核查；工具失败返回文本不抛异常；工具注册表是单一事实来源。

---

## 核心流程 3：长期记忆 RAG（V4）

**离线索引**：

```
data/cases/*.json → Pydantic 校验 → 精确去重 → 批量 Embedding → pgvector
```

**在线检索**：

```
报错日志 → Embedding → 余弦距离 top-k → 相似度下限过滤 → 注入 prompt
```

| 文件 | 作用 |
|---|---|
| `memory/schemas.py` | 案例契约（Create/Hit） |
| `memory/embedding.py` | text-embedding-v3 客户端（批量/重试/维度自检） |
| `memory/store.py` | pgvector 读写、HNSW、余弦距离 |
| `memory/retriever.py` | 检索 + 格式化 + 优雅降级 |
| `memory/ingest.py` | 幂等入库管线 |
| `memory/autowrite.py` | 自动沉淀（精确 + 语义双去重） |
| `scripts/embed_demo_v4.py` | 相似度矩阵实验 |
| `scripts/pgvector_smoke_v4.py` | 向量库冒烟 |
| `scripts/ingest_cases_v4.py` | 批量入库 |
| `scripts/rag_diagnose_v4.py` | 带/不带记忆对照实验 |
| `scripts/eval_retrieval_v4.py` | Hit@1 / Hit@3 / MRR |
| `data/cases/*.json` | 故障案例源文件 |

**关键设计**：一条案例 = 一个检索单元（不切块）；维度锁死；阈值按实测校准；记忆是增强项，失败要降级；没有评测指标的 RAG 优化都是拍脑袋。

---

## 核心流程 4：平台用例执行（V4.5）

**触发**：用户提交 YAML 接口用例。

```
YAML → 加载/校验 → 变量替换 → httpx 执行 → 断言 → RunResult
```

| 文件 | 作用 |
|---|---|
| `platform/model.py` | RequestSpec/ExpectSpec/TestCase/CaseFile |
| `platform/case_loader.py` | YAML 加载 + `{{var}}` 递归替换 |
| `platform/executor.py` | 发请求、异常分类、状态码/JSON 子集/耗时断言 |
| `platform/result.py` | CaseResult/RunResult |
| `platform/runner.py` | 批量执行，单条失败隔离 |
| `scripts/run_cases_v4.py` | CLI |
| `examples/api_cases.yaml` | 示例用例 |

**关键设计**：数据驱动（exe 可自带环境）；错误分类（connection/timeout/assertion/exception）；子集匹配；单条异常不影响整批。

---

## 核心流程 5：修复闭环（V4.5+）

**触发**：用例失败，用户点"修复"。

```
RunResult → 按 error_type 分组 → 规则评估 fixability
   → 可修：修复图（agent/tools/verify/persist）
   → 不可修：直接 unfixable（不调 LLM）
```

| 文件 | 作用 |
|---|---|
| `platform/repair_service.py` | 分组、评估、调用图、状态汇总 |
| `platform/assessment.py` | 规则化修复评估 |
| `platform/repair_models.py` | 五类消息、状态机、RepairResult |
| `platform/message_codec.py` | 领域消息 ↔ OpenAI 协议 |
| `platform/repair_graph.py` | LangGraph：agent → tools / verify → persist |
| `platform/agent_runner.py` | 环境/代码修复提示词 |
| `scripts/run_repair_v4.py` | 环境修复演示 |
| `examples/api_cases.yaml` | 用例 |
| `api/routes.py` 的 `/health/db` | 真实依赖探针 |

**关键设计**：平台负责"判"（重跑用例），Agent 负责"修"；`verification_failed` 暴露 Agent 吹牛；只有验证通过才沉淀。

---

## 核心流程 6：代码修复（V4.6）

**触发**：失败评估为代码问题，用户提供项目路径。

```
项目路径 → 代码工具注册表（沙箱）
   → list/read/search → replace_in_file
   → run_tests → verify → persist
```

| 文件 | 作用 |
|---|---|
| `agent/code_tools.py` | 沙箱、读写/搜索、构建测试、敏感文件拦截 |
| `scripts/run_code_repair_v4.py` | 代码修复 CLI（支持会话） |
| `examples/code_project/` | 示例 bug 项目 |
| `docs/adr/ADR-008-*.md` | 工具与沙箱决策 |

**关键设计**：路径沙箱、敏感文件禁止读取、写开关、命令白名单、优先项目 `.venv`；构建/测试会执行项目代码，只用于可信项目。

---

## 核心流程 7：会话 / API / 异步 / UI（V4.7-V4.8）

```
浏览器 UI
  → FastAPI /sessions /runs /repairs /tasks
  → SessionService + ContextBuilder
  → RepairGraph
  → SessionStore / RunStore / TaskManager（SQLite）
```

| 文件 | 作用 |
|---|---|
| `platform/session_models.py` | Session/SessionContext/SessionSummary |
| `platform/session_store.py` | SQLite 会话持久化（WAL） |
| `platform/context_builder.py` | 摘要 + 事实 + 最近 N 轮，按预算裁剪 |
| `platform/session_service.py` | 一轮 = 上下文 → 图 → 追加会话 |
| `platform/run_store.py` | run_id → 用例/环境/结果 |
| `platform/task_manager.py` | 线程池 + SQLite 任务状态 |
| `api/platform_routes.py` | 平台 API |
| `api/platform_schemas.py` | 请求/响应契约 |
| `static/platform.html` | 多会话 UI + 任务轮询 |
| `scripts/desktop_launcher.py` | 本地启动器（127.0.0.1） |
| `scripts/build_exe.py` + `docs/PACKAGING.md` | PyInstaller 打包 |

**关键设计**：完整会话给人看，模型只看摘要 + 事实 + 最近 N 轮；SQLite 而不是 JSON（并发/事务/查询）；任务用 task_id 解耦；只监听 127.0.0.1。

---

## 核心流程 8：服务端异步 / 部署 / 可观测（V5）

**Celery 模式**：

```
POST /async/runs 或 /async/repairs
  → Celery task（Redis broker）
  → worker 执行 run_cases / repair_run
  → result backend（Redis）
GET /async/tasks/{id} → PENDING/STARTED/SUCCESS/FAILURE
```

**部署**：

```
docker compose up
  → redis + pgvector + mysql + app + worker
  → app 监听 8123；worker 执行 Celery 任务
```

**可观测**：

- `/ws/logs`：WebSocket 推送 `logs/app_*.log` 新增内容；
- `git_log`：GitPython 读取最近提交，用于失败归因；
- `LANGSMITH_TRACING=true`：追踪 `llm_chat` 与 `repair_graph`（默认关闭）。

| 文件 | 作用 |
|---|---|
| `tasks/celery_app.py` | Celery + Redis 配置 |
| `tasks/repair_tasks.py` | `run_cases` / `repair_run` 任务 |
| `api/async_routes.py` | `/async/*` 接口 |
| `api/ws.py` | `/ws/logs` 实时日志 |
| `platform/tracing.py` | 可选 LangSmith 包装 |
| `Dockerfile` / `docker-compose.yml` | 容器化部署 |
| `docs/CELERY.md` / `docs/TRACING.md` | 运行说明 |

---

## 文件地图（按层）

| 层 | 目录/文件 |
|---|---|
| 入口 | `app.py`、`analyze.py`、`scripts/desktop_launcher.py` |
| API | `api/routes.py`、`api/parser.py`、`api/schemas.py`、`api/platform_routes.py`、`api/platform_schemas.py`、`api/async_routes.py`、`api/ws.py` |
| 任务 | `platform/task_manager.py`（本地）、`tasks/celery_app.py` + `tasks/repair_tasks.py`（Celery） |
| 部署 | `Dockerfile`、`docker-compose.yml`、`docs/CELERY.md` |
| 可观测 | `platform/tracing.py`、`docs/TRACING.md` |
| Agent | `agent/tool_registry.py`、`tools.py`、`code_tools.py`、`contracts.py`、`agentaction.py`、`graph.py`、`reactloop.py` |
| 记忆 | `memory/embedding.py`、`store.py`、`retriever.py`、`ingest.py`、`autowrite.py`、`schemas.py` |
| 平台 | `platform/model.py`、`case_loader.py`、`executor.py`、`result.py`、`runner.py`、`assessment.py`、`repair_service.py`、`repair_graph.py`、`repair_models.py`、`message_codec.py`、`agent_runner.py` |
| 会话/任务 | `platform/session_*.py`、`context_builder.py`、`run_store.py`、`task_manager.py` |
| 存储 | SQLite：`artifacts/sessions.db`、`tasks.db`、`runs.db`；向量：pgvector；Celery：Redis |
| 脚本 | `scripts/run_demo_v*.py`、`run_cases_v4.py`、`run_repair_v4.py`、`run_code_repair_v4.py`、`embed_demo_v4.py`、`eval_retrieval_v4.py` 等 |
| 测试 | `tests/test_parser.py`、`test_code_tools.py`、`test_session_store.py`、`test_run_store.py`、`test_task_manager.py` |
| 文档 | `README.md`、`docs/adr/ADR-000~010`、`docs/PACKAGING.md` |

---

## 数据契约地图

| 契约 | 文件 | 用途 |
|---|---|---|
| `DiagnosisResult` | `models.py` | 诊断结果 |
| `FailureCase` | `api/schemas.py` | JUnit 失败用例 |
| `AgentAction` | `agent/agentaction.py` | 手写 ReAct 动作 |
| `FinishPayload` | `agent/contracts.py` | finish 的结构化结论 |
| `SystemPrompt/UserQuestion/AssistantReply/ToolResult/ErrorFeedback` | `platform/repair_models.py` | 五类消息 |
| `RepairOutcome/RepairResult` | `platform/repair_models.py` | 修复结论/状态 |
| `TestCase/RequestSpec/ExpectSpec` | `platform/model.py` | YAML 用例 |
| `CaseResult/RunResult` | `platform/result.py` | 用例结果 |
| `Session/SessionContext` | `platform/session_models.py` | 会话与结构化事实 |

---

## 读代码顺序（建议）

1. `app.py` —— 组合根/生命周期
2. `api/platform_routes.py` —— API 边界/异步
3. `platform/task_manager.py` —— 任务状态机
4. `platform/session_service.py` + `context_builder.py` —— 会话记忆/上下文预算
5. `platform/repair_graph.py` —— Agent 闭环/验证/沉淀
6. `agent/code_tools.py` —— 沙箱/工具
7. `tasks/celery_app.py` + `api/async_routes.py` —— 服务端异步
8. `config.py` —— 配置/frozen 路径

---

## 面试自查题（先自己答，再对照代码）

### 架构
1. 用 2 分钟介绍项目，主线是什么？
2. V1→V4.8 每一版解决什么问题？为什么是这个顺序？
3. 为什么用 LangGraph？手写循环和图各解决了什么？
4. 为什么平台做"薄"，不直接接入 pytest？
5. 验证为什么由平台做，而不是 Agent 自己说成功？

### 深挖
6. LLM 重试为什么只重试 429/5xx，不重试 4xx？
7. Function Calling 和提示词 JSON 协议的区别？
8. RAG 离线/在线链路？为什么不切块？
9. 相似度阈值怎么定？为什么不能跨模型通用？
10. 自动沉淀怎么防污染？`verification_failed` 是什么？
11. 会话为什么不把全量历史发给模型？ContextBuilder 怎么裁剪？
12. 为什么用 SQLite 而不是 JSON？WAL 是什么？
13. 异步任务为什么不用 Celery？`max_workers=1` 的原因？
14. 代码工具沙箱怎么实现？能绕过吗？
15. 如果 Agent 改坏了代码，怎么发现？

### 质量与边界
16. 你怎么测自己的 Agent？哪些是单元测试，哪些靠 E2E？
17. RAG 的 Hit@1/MRR 怎么算？你怎么证明记忆有效？
18. 项目有哪些安全边界？还缺什么？
19. 要做成企业级产品，还缺什么？
20. 你最大的技术难点是什么？怎么解决的？
