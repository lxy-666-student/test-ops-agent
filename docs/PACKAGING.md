# 打包为本地 exe

目标：不租用域名、不暴露公网，双击 exe 启动本地服务并打开运维平台页面。

## 前置

```bash
pip install pyinstaller
```

## 构建

```bash
python scripts/build_exe.py
```

产物：`dist/test-ops-agent.exe`

## 运行

1. 在 exe 同目录放置 `.env`（参考 `.env.example`，至少填 `LLM_API_KEY`）；
2. 双击 `test-ops-agent.exe`；
3. 浏览器自动打开 `http://127.0.0.1:8123/platform.html`。

运行时会在 exe 同目录生成：

```
artifacts/sessions.db   # 会话
artifacts/tasks.db      # 异步任务状态
artifacts/runs.db       # 运行上下文
logs/                   # 日志
```

## 注意

- 只监听 `127.0.0.1`，局域网/公网无法访问；
- Docker 不是启动必需：没有 Docker 时，环境修复不可用，代码修复仍可用；
- 代码工具受工作区沙箱约束，但构建/测试会执行项目代码，只应在可信项目上使用；
- PyInstaller 单文件 exe 可能被杀软误报，正式分发需要代码签名；
- 首次启动体积较大（包含 Python 运行时和依赖），属正常现象。
