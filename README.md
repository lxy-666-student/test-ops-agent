
![CI](https://github.com/lxy-666-student/test-ops-agent/actions/workflows/ci.yml/badge.svg)

# test-ops-agent（测试运维智能体）

> 自动排查与修复测试故障的 AI Agent —— 从"日志分析脚本"到"企业级异步智能体"的渐进式实战项目。
>
> 📖 项目全景图（流程 → 功能 → 文件）：[docs/PROJECT_MAP.md](docs/PROJECT_MAP.md)

## 项目使命

测试环境中最耗时的不是"跑测试"，而是**故障定位与修复**。本项目构建一个智能体，做到：

1. 自动运行 Pytest 测试套件
2. 分析失败原因（区分**环境问题** vs **代码回归**）
3. 对环境问题自动执行修复（重启容器、清理脏数据）
4. 将历史故障案例沉淀为**长期记忆**（RAG）
5. 以**异步任务**的方式对外提供企业级服务

## 进度看板

| 版本 | 主题 | 状态 | 核心交付物 | 可量化指标 |
|---|---|---|---|---|
| V1.0 | 日志分析 CLI | ✅ 已完成 | analyze 命令行工具 | 诊断耗时 ~5s |
| V2.0 | FastAPI 诊断服务 | ✅ 已完成 | /diagnose 接口 + 原生前端 | 端到端 ~4.8s |
| V3.0 | 有行动力的 Agent | ✅ 已完成 | 手写 ReAct + LangGraph 重构 + Docker 工具 | MTTR 12.6s |
| V4.0 | 长期记忆 RAG | ✅ 已完成 | Embedding + pgvector + 自动沉淀 | Hit@1 90% / MRR 0.95 |
| V4.5 | 测试平台与修复闭环 | ✅ 已完成 | YAML 用例执行器 + 修复服务 | 修复验证 1/1 |
| V4.6 | 代码修复 | ✅ 已完成 | 沙箱代码工具 + 测试验证 | 代码修复 1/1 |
| V4.7 | 会话与上下文管理 | ✅ 已完成 | SQLite 会话 + 上下文裁剪 | 1 轮会话持久化 |
| V4.8 | 平台 API + 本地异步 | ✅ 已完成 | TaskManager + API + 本地 UI + 打包 | 异步修复 1/1 |
| V5.0 | 服务端异步 | ✅ 已完成 | Celery + Redis + `/async/*` API | 任务注册/eager 成功 |
| V5.1 | 部署与可观测 | ✅ 已完成 | Docker/Compose + WebSocket + GitPython + LangSmith | 容器化/实时日志 |

### V2.0 子任务

- [x] JUnit XML 解析器 + 单元测试（tests/ 与 fault_injection 分离，全绿信号可信）
- [x] FastAPI 服务：/diagnose + /health + lifespan 单例 LLM 客户端
- [x] 请求日志中间件（方法/路径/状态码/耗时）
- [x] 原生前端 index.html（fetch + FormData，零框架零构建）
- [x] 一键演示脚本（五幕剧）+ E2E 真实 LLM 诊断验证
- [x] ADR-002（FastAPI 选型、同步端点、单例客户端、测试分离）

### V3.0 子任务

- [x] 手写 ReAct 循环（思考-行动-观察）+ Pydantic 动作契约
- [x] Docker 真工具（restart/logs，单例客户端，异常转文本不抛错）
- [x] 真实自愈实战：故障注入停掉 MySQL → Agent 亲手救活（docker ps 铁证）
- [x] LangGraph StateGraph 重构（调度器图化，tools/prompts/契约零改动）
- [x] 五幕剧演示脚本（docker SDK 编程式故障注入）+ MTTR 指标
- [x] ADR-003（先手写理解本质，后框架重构的决策记录）

### V4.0 子任务

- [x] EmbeddingClient：批量分批 + 维度自检 + 选择性重试（text-embedding-v3，1024 维）
- [x] pgvector 环境 + 案例表（HNSW 索引，余弦距离检索，只召回成功案例）
- [x] 案例入库管线：Pydantic 校验 → 归一化去重 → 批量向量化 → 单事务入库
- [x] 幂等验证：连续两次运行 3 入库/2 跳过 → 0 入库/5 跳过；坏文件不影响整批
- [x] V4-U5：检索结果注入诊断 Prompt（相似度下限过滤 + 记忆不可用时优雅降级）
- [x] V4-U6：自愈成功后自动沉淀（事实核查 + 双去重）+ 工具注册表 + 检索评测
- [x] 工具调用协议升级：提示词 JSON → 原生 Function Calling（JSON Schema 下发）

### V4.5 子任务

- [x] YAML 接口用例契约（method/url/params/headers/body/expect）
- [x] 执行器：httpx 请求、异常分类、状态码/JSON 子集/耗时断言
- [x] 批量执行与 CLI（退出码、失败汇总）
- [x] 失败分组 + 规则化修复评估（fixable / likely_unfixable / unknown）
- [x] 平台修复图（LangGraph：agent → tools / verify → persist）
- [x] 修复服务：Agent 修复 → 平台重跑验证 → 仅成功沉淀
- [x] 五类消息契约（SystemPrompt/UserQuestion/AssistantReply/ToolResult/ErrorFeedback）
- [x] `/health/db` 依赖探针 + 端到端修复演示

### V4.6 子任务

- [x] 工作区沙箱（路径逃逸拒绝、忽略目录、读写大小限制、敏感文件拦截）
- [x] 代码工具：list/read/search/project_info/git_status/git_diff
- [x] 写入工具：replace_in_file / create_file / write_file（覆盖需显式确认）
- [x] 构建测试白名单：pytest / mvn / gradle / cmake / make
- [x] 项目 venv 自动探测，避免依赖不匹配
- [x] 修复图支持注入工具注册表，代码修复复用 verify/persist
- [x] 示例项目：`a - b` → `a + b`，测试通过，状态 repaired

### V4.7 子任务

- [x] Session 契约：rounds + summary + 结构化 context
- [x] SQLite 持久化（会话列表、轮次追加、摘要/上下文更新）
- [x] ContextBuilder：摘要 + 事实 + 最近 N 轮，按预算裁剪
- [x] SessionService：一轮 = 构建上下文 → 修复图 → 追加会话
- [x] 代码修复支持 `--session-id` / `--message` 多轮追问

### V4.8 子任务

- [x] RunStore：run_id → 完整用例/环境/结果（SQLite）
- [x] 本地 TaskManager：线程池 + 任务状态（pending/running/succeeded/failed）
- [x] 平台 API：/sessions、/runs、/repairs、/tasks
- [x] 本地 UI：多会话、发送修复、任务轮询（platform.html）
- [x] 桌面启动器 + PyInstaller 打包脚本
- [x] 实测：异步修复任务 succeeded / repaired，代码修复 1 passed

### V5.0 子任务

- [x] Celery + Redis 任务（`run_cases` / `repair_run`）
- [x] `/async/runs`、`/async/repairs`、`/async/tasks/{id}`
- [x] 本地 TaskManager 保留为 exe 默认，Celery 作为服务端模式
- [x] `docs/CELERY.md`（Windows `--pool=solo`）

### V5.1 子任务

- [x] Dockerfile + docker-compose（redis/pgvector/mysql/app/worker）
- [x] `/health/db` 支持容器内 `DB_HEALTH_HOST`
- [x] WebSocket `/ws/logs` 实时日志
- [x] GitPython `git_log` 归因工具
- [x] 可选 LangSmith 追踪（`LANGSMITH_TRACING=true`）
- [x] ADR-011、CELERY/TRACING 文档

## 量化指标

| 指标 | 基准值（人工，估算） | Agent 实测 | 说明 |
|---|---|---|---|
| 单次故障诊断耗时 | 10~15 分钟 | **~5 秒** | V1.0：从"拿到报错日志"到"得到结构化诊断" |
| 端到端诊断耗时 | 10~15 分钟 | **~4.8 秒** | V2.0：从"上传 JUnit XML"到"拿到 JSON 诊断"（含服务端 LLM 4.73s） |
| 诊断置信度 | - | 95% | LLM 自评（qwen-plus） |
| 故障分类准确率 | - | 3/3 | 除零错误 → 代码回归，判定正确 |
| MTTR 故障修复时长 | 10~15 分钟（人工） | **12.6 秒** | V3.0：从故障注入到 Agent 恢复容器（4 轮迭代） |
| MTTR（原生工具调用） | 10~15 分钟（人工） | **11.9 秒** | V4.0：Function Calling + 验证 + 沉淀（5 轮） |
| 相似案例检索 top1 | - | **0.832** | V4.0：查询"MySQL 被拒绝，容器好像停了"命中"容器停止运行" |
| 入库幂等性 | - | **100%** | V4.0：重复运行 0 新增、全部跳过 |
| 记忆对诊断的影响 | 通用建议（`systemctl status mysql`） | **环境特定命令**（`docker ps` / `docker start mysql`） | V4.0 对照实验：带记忆的诊断直接命中容器场景 |
| 检索 Hit@1 / Hit@3 | - | **90% / 100%** | V4.0 评测：10 条人工改写查询 |
| 检索 MRR | - | **0.950** | 正确答案平均排在很靠前的位置 |
| 负样本误召回 | 2/2（无阈值） | **0/2**（阈值 0.5） | 相似度下限过滤的实证 |
| 修复闭环验证 | - | **1/1** | V4.5：MySQL 停止 → Agent 重启 → 重跑 db_health 通过 |
| 代码修复验证 | - | **1/1** | V4.6：`add` 实现错误 → Agent 改代码 → pytest 通过 |
| 会话持久化 | - | **1/1** | V4.7：会话与 1 轮修复写入 SQLite，可继续追问 |
| 异步修复任务 | - | **1/1** | V4.8：`task_id` 轮询 → succeeded / repaired |

> 注：基准值是对"人工读日志、查文档、定位根因"的保守估算，非严格对照实验。
> 面试被问到时，如实说明这是模拟场景下的演示指标即可 —— 诚实比夸张更值钱。

## 快速开始

### V1.0（命令行）

```bash
cd E:/DevProjects/test-ops-agent
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
cp .env.example .env          # 填入 LLM_API_KEY
.venv/Scripts/python scripts/run_demo_v1.py
```

### V2.0（Web 服务）

```bash
# 方式 A：一键演示（起服务 → 上传诊断 → 清理）
.venv/Scripts/python scripts/run_demo_v2.py

# 方式 B：手动启动服务，浏览器体验
.venv/Scripts/python -m uvicorn src.test_ops_agent.app:app --port 8123
# 浏览器打开 http://127.0.0.1:8123  （交互式前端 + 自动 API 文档 /docs）
```

### V3.0（自愈 Agent 五幕剧）

```bash
# 前置：Docker Desktop 运行中，且 mysql:8.0 镜像已拉取（国内需配镜像加速器）
.venv/Scripts/python scripts/run_demo_v3.py
# 效果：注入故障（stop mysql）→ Agent 4 轮自愈 → 输出 MTTR 秒数
```

### V4.0（长期记忆）

```bash
# 前置：Docker 启动 pgvector（宿主端口 5434）
docker run -d --name pgvector -e POSTGRES_PASSWORD=test123 -p 5434:5432 pgvector/pgvector:pg16

# 相似度实验 / 向量库冒烟 / 案例批量入库（幂等）
.venv/Scripts/python scripts/embed_demo_v4.py
.venv/Scripts/python scripts/pgvector_smoke_v4.py
.venv/Scripts/python scripts/ingest_cases_v4.py

# 对照实验：带记忆 vs 不带记忆的诊断质量
.venv/Scripts/python scripts/rag_diagnose_v4.py

# 检索评测：Hit@1 / Hit@3 / MRR（含阈值开/关对比）
.venv/Scripts/python scripts/eval_retrieval_v4.py
```

### V4.5（测试平台与修复闭环）

```bash
# 前置：FastAPI 服务运行中；MySQL 容器存在（端口 3307）
.venv/Scripts/python scripts/run_cases_v4.py --file examples/api_cases.yaml

# 修复闭环：停止 MySQL 后运行，Agent 自动修复并重跑验证
docker stop mysql
.venv/Scripts/python scripts/run_repair_v4.py --file examples/api_cases.yaml \
    --env-hint "MySQL 容器名为 mysql，映射到宿主端口 3307"
```

### V4.6（代码修复）

```bash
# 示例项目里 add 被写成了 a - b，Agent 会读代码、改文件、跑测试验证
.venv/Scripts/python scripts/run_code_repair_v4.py \
    --project examples/code_project --tool pytest
# 测试参数放在最后：--test-args -q

# 继续修改（同一会话）
.venv/Scripts/python scripts/run_code_repair_v4.py \
    --project examples/code_project --tool pytest \
    --session-id sess_xxx --message "不要改函数签名，换一种实现"
```

### V4.8（平台 API / 本地 UI / 打包）

```bash
# 启动本地平台（自动打开浏览器）
.venv/Scripts/python scripts/desktop_launcher.py
# 或手动启动：uvicorn src.test_ops_agent.app:app --port 8123
# 页面：http://127.0.0.1:8123/platform.html
# API 文档：http://127.0.0.1:8123/docs

# 打包 exe（需要 pip install pyinstaller）
.venv/Scripts/python scripts/build_exe.py
```

打包说明见 [docs/PACKAGING.md](docs/PACKAGING.md)。

### V5.0（Celery + Docker 服务端模式）

```bash
# 一键起完整环境（redis + pgvector + mysql + app + worker）
cp .env.example .env        # 填入 LLM_API_KEY
docker compose up -d --build

# 异步接口
# POST /async/runs、POST /async/repairs、GET /async/tasks/{id}
# 详见 docs/CELERY.md

# 本地只起 Redis + worker（不使用 compose）
docker run -d --name redis -p 6379:6379 redis:7-alpine
.venv/Scripts/celery -A src.test_ops_agent.tasks.celery_app.celery_app worker --loglevel=info --pool=solo

# 实时日志：ws://127.0.0.1:8123/ws/logs
# LangSmith：见 docs/TRACING.md
```

## 目录结构

```
test-ops-agent/
├── src/test_ops_agent/         # 核心包
│   ├── app.py                  #   FastAPI 应用工厂 + lifespan + 请求日志中间件
│   ├── api/                    #   HTTP 接口层
│   │   ├── routes.py           #     /diagnose /health /health/db
│   │   ├── platform_routes.py  #     会话/运行/修复/任务
│   │   ├── async_routes.py     #     Celery /async/* 接口
│   │   ├── ws.py               #     WebSocket /ws/logs
│   │   ├── schemas.py          #     接口数据契约（与领域模型分离）
│   │   └── parser.py           #     JUnit XML 解析器
│   ├── static/index.html       #   原生前端（零框架）
│   ├── config.py               #   Pydantic Settings：.env 配置管理
│   ├── models.py               #   领域模型：DiagnosisResult
│   ├── prompts.py              #   Prompt 模板（当代码管理）
│   ├── llm.py                  #   LLM 客户端：httpx + tenacity 选择性重试
│   ├── logging_config.py       #   Loguru 统一日志配置
│   ├── analyze.py              #   V1.0 CLI 入口
│   ├── agent/                  #   V3.0/V4.0 Agent 层
│   │   ├── contracts.py        #     FinishPayload（finish 的 JSON Schema）
│   │   ├── agentaction.py      #     AgentAction（手写 ReAct 教学版契约）
│   │   ├── tool_registry.py    #     工具注册表：自动生成 Function Schema
│   │   ├── tools.py            #     Docker 工具（restart/logs/status/finish）
│   │   ├── code_tools.py       #     代码工具（读写/搜索/构建测试，工作区沙箱）
│   │   ├── reactloop.py        #     手写 ReAct 循环（V3.1，理解本质用）
│   │   └── graph.py            #     原生 Function Calling：agent→tools/verify→persist
│   ├── memory/                 #   V4.0 长期记忆层
│       ├── schemas.py          #     案例数据契约（FailureCaseCreate/Hit）
│       ├── embedding.py        #     EmbeddingClient（text-embedding-v3）
│       ├── store.py            #     CaseStore（pgvector 读写 + 余弦距离检索）
│       ├── retriever.py        #     检索 + 格式化 + 优雅降级
│       ├── ingest.py           #     入库管线（校验 → 去重 → 向量化 → 入库）
│       └── autowrite.py        #     自动沉淀（精确 + 语义双去重）
│   └── platform/               #   V4.5 测试平台层
│       ├── model.py            #     YAML 用例契约
│       ├── case_loader.py      #     加载 + {{var}} 替换
│       ├── executor.py         #     HTTP 执行 + 断言
│       ├── result.py           #     用例结果契约
│       ├── runner.py           #     批量执行
│       ├── assessment.py       #     修复评估（纯规则）
│       ├── repair_models.py    #     修复层契约（五类消息 + 状态机）
│       ├── message_codec.py    #     领域消息 ↔ OpenAI 协议转换
│       ├── agent_runner.py     #     修复提示词构建
│       ├── repair_graph.py     #     LangGraph：agent → tools / verify → persist
│       ├── repair_service.py   #     分组 → 评估 → 调用修复图
│       ├── session_models.py   #     会话契约（rounds/summary/context）
│       ├── session_store.py    #     SQLite 会话持久化
│       ├── context_builder.py  #     摘要 + 事实 + 最近 N 轮（按预算裁剪）
│       ├── session_service.py  #     多轮会话与修复图编排
│       ├── run_store.py        #     run_id → 用例/环境/结果（SQLite）
│       ├── task_manager.py     #     本地异步任务（线程池 + SQLite 状态）
│       └── tracing.py          #     可选 LangSmith 追踪（默认关闭）
│   └── tasks/                  #   V5 Celery 任务
│       ├── celery_app.py       #     Celery + Redis 配置
│       └── repair_tasks.py     #     run_cases / repair_run
├── data/cases/                 #   故障案例源文件（每条一个 JSON）
├── scripts/
│   ├── run_demo_v1.py          #   V1.0 一键演示
│   ├── run_demo_v2.py          #   V2.0 一键演示（五幕剧）
│   ├── run_demo_v3.py          #   V3.0 五幕剧自愈演示（故障注入 + MTTR）
│   ├── embed_demo_v4.py        #   V4.0 相似度矩阵实验
│   ├── pgvector_smoke_v4.py    #   V4.0 向量库冒烟测试
│   ├── ingest_cases_v4.py      #   V4.0 案例批量入库（幂等）
│   ├── rag_diagnose_v4.py      #   V4.0 带记忆/不带记忆对照实验
│   ├── eval_retrieval_v4.py    #   V4.0 检索评测（Hit@1/Hit@3/MRR）
│   ├── run_cases_v4.py         #   V4.5 执行 YAML 用例
│   ├── run_repair_v4.py        #   V4.5 修复闭环演示
│   ├── run_code_repair_v4.py   #   V4.6 代码修复闭环演示
│   ├── desktop_launcher.py     #   本地启动器（自动打开浏览器）
│   ├── build_exe.py            #   PyInstaller 打包脚本
│   └── clean_v1.py             #   一键重置（只删可再生产物）
├── tests/
│   ├── test_parser.py          #   单元测试（必须全绿）
│   ├── fixtures/               #   测试夹具（示例 JUnit XML）
│   └── fault_injection/        #   故障注入演示套件（故意挂，演示时手动跑）
├── docs/adr/                   #   架构决策记录
├── docs/CELERY.md              #   V5 Celery 服务端模式
├── docs/TRACING.md             #   LangSmith 可观测性
├── Dockerfile                  #   容器镜像
├── docker-compose.yml          #   redis/pgvector/mysql/app/worker
├── pytest.ini                  #   pytest 配置（norecursedirs 隔离故障注入）
├── requirements.txt
└── .env.example                #   环境变量模板（.env 不进 git）
```

## 工程铁律（ADR-000）

1. **日志**：Loguru 统一管理；`print` 仅用于产品输出，禁止调试用
2. **重试**：第三方 API 调用必须选择性重试（网络错误/429/5xx 重试，4xx 不重试）
3. **数据契约**：跨模块数据一律 Pydantic 模型，禁止裸 dict
4. **密钥**：敏感信息走 `.env`（已 gitignore），禁止硬编码

## ADR 索引

| 编号 | 主题 |
|---|---|
| [ADR-000](docs/adr/ADR-000-项目章程与工程基线.md) | 项目章程与工程基线 |
| [ADR-001](docs/adr/ADR-001-V1.0技术选型.md) | V1.0 选型：httpx/tenacity/Loguru/Pydantic/DashScope |
| [ADR-002](docs/adr/ADR-002-V2.0技术选型.md) | V2.0 选型：FastAPI/ElementTree/同步端点/单例客户端/测试分离 |
| [ADR-003](docs/adr/ADR-003-V3.0技术选型.md) | V3.0 选型：手写 ReAct 先行、LangGraph 后置重构 |
| [ADR-004](docs/adr/ADR-004-V4.0技术选型.md) | V4.0 选型：Embedding 模型、pgvector、原生 SQL、不切块、精确去重 |
| [ADR-005](docs/adr/ADR-005-V4.0自动记忆与工具注册.md) | V4.0-U6：事实核查验证、自动沉淀、工具注册表、评测方法 |
| [ADR-006](docs/adr/ADR-006-V4.0原生FunctionCalling.md) | V4.0：工具调用协议从提示词 JSON 升级为原生 Function Calling |
| [ADR-007](docs/adr/ADR-007-V4.5测试平台与修复闭环.md) | V4.5：薄平台形态、平台验证、规则化评估、五类消息契约 |
| [ADR-008](docs/adr/ADR-008-V4.6代码修复工具与沙箱.md) | V4.6：代码工具、工作区沙箱、白名单构建、注入式工具注册表 |
| [ADR-009](docs/adr/ADR-009-V4.7会话管理与上下文构建.md) | V4.7：会话分层、SQLite 持久化、上下文预算裁剪 |
| [ADR-010](docs/adr/ADR-010-V4.8平台API本地异步与桌面打包.md) | V4.8：平台 API、本地 TaskManager、本地 UI、PyInstaller 打包 |
| [ADR-011](docs/adr/ADR-011-V5.0Celery部署与可观测性.md) | V5：Celery 服务端模式、Docker 部署、WebSocket、GitPython、LangSmith |

## 常见问题

| 症状 | 原因 | 解决 |
|---|---|---|
| pip 安装报 `from versions: none` | 国内直连 PyPI 不通 | 加 `-i https://pypi.tuna.tsinghua.edu.cn/simple` |
| 终端中文乱码 | Windows 控制台默认 GBK | 使用 Windows Terminal；脚本已强制 UTF-8 |
| 报 `未配置 LLM_API_KEY` | .env 没填 key | 复制 .env.example 为 .env 并填入 |
| 报 401 认证失败 | key 错误/未开通 | 检查百炼控制台 API-KEY，确认模型 qwen-plus 已开通 |
| 报 429/超时 | 服务端限流/网络抖动 | 已自动指数退避重试，看 logs/ 里的重试日志 |
| 上传报 400 | 文件不是合法 JUnit XML | 用 `pytest --junitxml=xxx.xml` 生成 |
| 上传报 413 | 文件超 5MB 上限 | 调 `.env` 的 MAX_UPLOAD_BYTES |
| 诊断报 502 | LLM 服务不可用 | 检查 key 余额/网络，看服务端 logs/ |
| 启动报 `python-multipart` 相关错误 | FastAPI 文件上传硬依赖漏装 | `pip install python-multipart` |
| 端口 8123 被占用 | 别的程序占了 | 换端口：`--port 8124`（演示脚本同步改 PORT 常量） |
| V3 演示报"端口 3306 被占用" | 本机装有本地 MySQL 服务 | 脚本已映射到宿主 3307，无需处理 |
| V4 报 `ConnectionTimeout` | Docker Desktop 未启动，或 pgvector 容器未运行 | 启动 Docker Desktop 后 `docker start pgvector`；DSN 已设 `connect_timeout=5` 快速失败 |

## 踩坑实录（V2.0 E2E 发现并修复）

**双写文件导致 XML 损坏**：演示脚本第 1 幕曾把 pytest 的控制台输出和 `--junitxml` 报告重定向到同一个文件——两个写入方互相覆盖，产出损坏的 XML，被 `/diagnose` 的 400 防线拦下。修复：控制台输出改道 `pytest_run.log`，报告文件由 pytest 独占写入。**启示：E2E 测试存在的意义就是抓这种"单元测试永远测不到"的集成问题。**

## Roadmap

- ✅ **V3.0**：手写 ReAct 循环 + LangGraph 重构 + Docker 自愈工具（MTTR 12.6s）
- **V4.0**：pgvector + RAG 记忆 + 自动案例沉淀（架构设计）
- ✅ **V5.0**：Celery + Redis 服务端模式 + Docker 部署 + WebSocket 实时日志（高并发工程化）
- ✅ **V5.1**：GitPython 提交归因 + 可选 LangSmith 追踪
