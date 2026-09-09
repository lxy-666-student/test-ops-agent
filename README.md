# test-ops-agent（测试运维智能体）

> 自动排查与修复测试故障的 AI Agent —— 从"日志分析脚本"到"企业级异步智能体"的渐进式实战项目。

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
| V2.0 | FastAPI 诊断服务 | ⬜ 待开始 | /diagnose 接口 + 前端 | 接口 P95 响应时间 |
| V3.0 | 有行动力的 Agent | ⬜ 待开始 | LangGraph 手写 ReAct + Docker 工具 | 故障自愈成功率 |
| V4.0 | 长期记忆 RAG | ⬜ 待开始 | pgvector + 案例沉淀 | 相似案例命中率 |
| V5.0 | 异步调度 | ⬜ 待开始 | Celery + Redis 任务队列 | 并发任务数 |

### V1.0 子任务

- [x] 项目骨架 + 工程铁律 + ADR-000/001
- [x] LLM 客户端（httpx 直连协议 + tenacity 选择性重试）
- [x] Loguru 日志系统（终端 + 落盘轮转）
- [x] Pydantic 数据契约（DiagnosisResult Schema）
- [x] analyze CLI + 一键演示脚本 + 重置脚本
- [x] 端到端演示验证（真实 LLM 诊断）

## V1.0 量化指标

| 指标 | 基准值（人工，估算） | Agent 实测 | 说明 |
|---|---|---|---|
| 单次故障诊断耗时 | 10~15 分钟 | **~5 秒** | 从"拿到报错日志"到"得到结构化诊断" |
| 诊断置信度 | - | 95% | LLM 自评（qwen-plus） |
| 故障分类准确率 | - | 2/2 | 除零错误 → 代码回归，判定正确 |

> 注：基准值是对"人工读日志、查文档、定位根因"的保守估算，非严格对照实验。
> 面试被问到时，如实说明这是模拟场景下的演示指标即可 —— 诚实比夸张更值钱。

## 快速开始（V1.0）

```bash
# 1. 进入项目目录
cd E:/DevProjects/test-ops-agent

# 2. 创建虚拟环境并安装依赖（国内网络用清华镜像）
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 3. 配置 API Key（阿里云百炼 DashScope）
cp .env.example .env        # 然后编辑 .env，填入 LLM_API_KEY

# 4. 一键演示：跑挂测试 -> 捕获日志 -> LLM 诊断
.venv/Scripts/python scripts/run_demo_v1.py
```

手动分步执行（等价）：

```bash
.venv/Scripts/python -m pytest tests/ -v > artifacts/error.log 2>&1   # 预期 1 failed
.venv/Scripts/python -m src.test_ops_agent.analyze artifacts/error.log
```

## 目录结构

```
test-ops-agent/
├── src/test_ops_agent/     # 核心包
│   ├── config.py           #   Pydantic Settings：.env 配置管理
│   ├── models.py           #   数据契约：DiagnosisResult Schema
│   ├── prompts.py          #   Prompt 模板（当代码管理）
│   ├── llm.py              #   LLM 客户端：httpx + tenacity 选择性重试
│   ├── logging_config.py   #   Loguru 统一日志配置
│   └── analyze.py          #   V1.0 CLI 入口
├── scripts/
│   ├── run_demo_v1.py      #   一键演示
│   └── clean_v1.py         #   一键重置（只删可再生产物）
├── tests/test_sample.py    #   示例套件（故意含一个必挂用例）
├── docs/adr/               #   架构决策记录
├── requirements.txt
└── .env.example            #   环境变量模板（.env 不进 git）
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

## 常见问题

| 症状 | 原因 | 解决 |
|---|---|---|
| pip 安装报 `from versions: none` | 国内直连 PyPI 不通 | 加 `-i https://pypi.tuna.tsinghua.edu.cn/simple` |
| 终端中文乱码 | Windows 控制台默认 GBK | 使用 Windows Terminal；脚本已强制 UTF-8 |
| 报 `未配置 LLM_API_KEY` | .env 没填 key | 复制 .env.example 为 .env 并填入 |
| 报 401 认证失败 | key 错误/未开通 | 检查百炼控制台 API-KEY，确认模型 qwen-plus 已开通 |
| 报 429/超时 | 服务端限流/网络抖动 | 已自动指数退避重试，看 logs/ 里的重试日志 |

## Roadmap

- **V2.0**：FastAPI + JUnit XML 解析 + 原生前端（全栈思维）
- **V3.0**：LangGraph StateGraph 手写 ReAct 循环 + Docker 工具（AI 应用核心）
- **V4.0**：pgvector + RAG 记忆 + 自动案例沉淀（架构设计）
- **V5.0**：Celery + Redis 异步调度 + LangFuse 可观测性（高并发工程化）
