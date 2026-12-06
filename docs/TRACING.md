# 可观测性（可选）：LangSmith 追踪

默认关闭，零开销。开启后可以看：

- `llm_chat`：每次原生 Function Calling 的输入/输出；
- `repair_graph`：一次修复图的执行（含工具调用与验证结果）。

## 开启

在 `.env` 中：

```text
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_PROJECT=test-ops-agent
```

重启服务后，`TypedChatClient.chat` 和 `run_repair_graph` 会自动上报到 LangSmith。

## 实现方式

`platform/tracing.py` 提供 `@traceable(name, run_type)`：

- 环境变量未开启时，直接返回原函数（零成本）；
- 开启时用 `langsmith.traceable` 包裹；
- 未安装 `langsmith` 时只打 warning，不影响主流程。

`TypedChatClient.chat` 使用 `run_type="llm"`，`run_repair_graph` 使用 `run_type="chain"`。

## 隐私提醒

追踪会包含提示词、工具参数和部分日志。使用私有项目，不要把生产密钥/用户数据带进 trace。

## LangFuse

当前未接入。`platform/tracing.py` 是唯一接入点，后续可以在这里换成 LangFuse callback，而不改业务代码。
