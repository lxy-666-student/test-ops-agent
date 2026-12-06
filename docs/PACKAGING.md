# 打包为本地 exe

目标：不租用域名、不暴露公网，双击 exe 打开 PySide6 原生窗口。

## 前置

```bash
pip install pyinstaller
pip install -r requirements-ui.txt
```

## 构建

```bash
python scripts/build_exe.py
```

产物：`dist/test-ops-agent.exe`

## 运行

1. 在 exe 同目录放置 `.env`（参考 `.env.example`，至少填 `LLM_API_KEY`）；
2. 双击 `test-ops-agent.exe`；
3. 打开 PySide6 原生窗口（后台自动启动 `127.0.0.1:8123`）。

运行时会在 exe 同目录生成：

```
artifacts/sessions.db   # 会话
artifacts/tasks.db      # 本地任务状态
artifacts/runs.db       # 运行上下文
artifacts/cases.db      # 嵌入式案例库（sqlite-vec）
logs/                   # 日志
```

## 注意

- 只监听 `127.0.0.1`，局域网/公网无法访问；
- Docker 不是启动必需：`/capabilities` 检测不到 Docker 时，窗口降级为只读诊断；代码修复仍可用；
- 代码工具受工作区沙箱约束，但构建/测试会执行项目代码，只应在可信项目上使用；
- PyInstaller 单文件 exe 可能被杀软误报，正式分发需要代码签名；
- 首次启动体积较大（包含 Python 运行时、PySide6 和依赖），属正常现象；
- `build_exe.py` 已收集 PySide6 与 sqlite_vec；如果启动报缺扩展，优先检查这两个包。
