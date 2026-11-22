"""RunStore 持久化测试。"""
from src.test_ops_agent.platform.model import ExpectSpec, RequestSpec, TestCase
from src.test_ops_agent.platform.result import CaseResult, RunResult
from src.test_ops_agent.platform.run_store import RunStore


def test_run_store_roundtrip(tmp_path):
    store = RunStore(tmp_path / "runs.db")
    cases = [
        TestCase(
            id="health",
            name="健康检查",
            request=RequestSpec(method="GET", url="/health"),
            expect=ExpectSpec(status=200),
        )
    ]
    result = RunResult(
        results=[CaseResult(case_id="health", name="健康检查", passed=True, status_code=200)]
    )

    run_id = store.save(cases, {"base_url": "http://127.0.0.1:8123"}, result)
    loaded_cases, env, loaded_result = store.get(run_id)

    assert loaded_cases[0].id == "health"
    assert env["base_url"] == "http://127.0.0.1:8123"
    assert loaded_result.ok
