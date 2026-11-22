"""会话存储与上下文构建的单元测试。"""
from datetime import datetime

from src.test_ops_agent.platform.context_builder import ContextBuilder
from src.test_ops_agent.platform.repair_models import (
    AgentRound,
    AssistantReply,
    RepairOutcome,
    SystemPrompt,
    UserQuestion,
)
from src.test_ops_agent.platform.session_models import SessionContext
from src.test_ops_agent.platform.session_store import SessionStore


def _round(index: int) -> AgentRound:
    now = datetime.now()
    return AgentRound(
        round_id=f"r{index}",
        messages=[
            SystemPrompt(content="system"),
            UserQuestion(content=f"问题{index}"),
            AssistantReply(content="完成"),
        ],
        outcome=RepairOutcome(
            claimed_success=True,
            root_cause=f"根因{index}",
            solution=f"方案{index}",
        ),
        started_at=now,
        finished_at=now,
    )


def test_session_store_roundtrip(tmp_path):
    store = SessionStore(tmp_path / "sessions.db")
    session = store.create("测试会话", SessionContext(project_root="/tmp/project"))
    store.append_round(session.id, _round(1))
    store.append_round(session.id, _round(2))

    loaded = store.get(session.id)
    assert len(loaded.rounds) == 2
    assert loaded.context.project_root == "/tmp/project"

    summaries = store.list()
    assert summaries[0].round_count == 2


def test_context_builder_keeps_recent_rounds_only(tmp_path):
    store = SessionStore(tmp_path / "sessions.db")
    session = store.create("上下文", max_context_chars=1200)
    for index in range(5):
        store.append_round(session.id, _round(index))

    loaded = store.get(session.id)
    messages = ContextBuilder(recent_rounds=2).build(loaded, "当前问题", "系统提示")

    text = "\n".join(message.content for message in messages if hasattr(message, "content"))
    assert "问题0" not in text          # 早期轮次被裁掉
    assert "问题3" in text and "问题4" in text
    assert isinstance(messages[-1], UserQuestion)
    assert messages[-1].content == "当前问题"
