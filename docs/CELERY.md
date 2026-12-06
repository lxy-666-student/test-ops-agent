# V5 服务端模式：Celery + Redis

本地 exe 默认使用 `platform/task_manager.py`（线程池 + SQLite），不需要 Redis。
需要多 worker、可横向扩展的服务端部署时，使用本页的 Celery 模式。

## 1. 启动 Redis

```bash
# 单独启动
docker run -d --name redis -p 6379:6379 redis:7-alpine

# 或用 compose（会同时启动 pgvector/mysql/app/worker）
docker compose up -d redis
```

## 2. 启动 worker

Windows 必须加 `--pool=solo`（Celery 的 prefork 在 Windows 不支持）：

```bash
.venv/Scripts/celery -A src.test_ops_agent.tasks.celery_app.celery_app worker --loglevel=info --pool=solo
```

Linux/macOS 可以去掉 `--pool=solo`。

## 3. 异步 API

| 方法 | 路径 | 作用 |
|---|---|---|
| POST | `/async/runs` | 提交“运行 YAML 用例”任务 |
| POST | `/async/repairs` | 提交“修复 run 的失败组”任务 |
| POST | `/async/pytest` | 在指定项目里异步运行 pytest 套件 |
| GET | `/async/tasks/{id}` | 查询 Celery 任务状态与结果 |

示例：

```bash
curl -X POST http://127.0.0.1:8123/async/runs \
  -H "Content-Type: application/json" \
  -d '{"cases_path":"E:/DevProjects/test-ops-agent/examples/api_cases.yaml","base_url":"http://127.0.0.1:8123"}'

curl http://127.0.0.1:8123/async/tasks/<task_id>
```

状态值：`PENDING / STARTED / SUCCESS / FAILURE`。

## 4. 注意

- Celery worker 和 API 是不同进程；两者通过 `artifacts/runs.db` 共享运行上下文。
  多机部署时应把 `RunStore` 换成 PostgreSQL，而不是共享 SQLite 文件。
- `run_cases_task` 的 `cases_path` 是 worker 进程可见的路径；Docker 里应使用容器内路径（如 `/app/examples/api_cases.yaml`）。
- 默认 `/runs`、`/repairs` 仍是本地 TaskManager；`/async/*` 才是 Celery 路径。
- 本地没有 Redis 时可以用 `task_always_eager=True` 验证任务体（不经过 broker）。

## 5. 为什么保留两套

| 场景 | 用哪个 |
|---|---|
| 单机 exe / 本地演示 | 本地 TaskManager（零依赖） |
| 服务端 / 多 worker / 横向扩展 | Celery + Redis |
| 验收 V5 的 Celery 要求 | `/async/*` + worker |

这是有意的双后端：**产品形态决定默认后端，而不是为了炫技强上 Celery**。
