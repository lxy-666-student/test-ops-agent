"""嵌入式案例库（sqlite-vec）测试。"""
from src.test_ops_agent.memory.schemas import FailureCaseCreate
from src.test_ops_agent.memory.store import CaseStore


def _vec(index: int) -> list[float]:
    vector = [0.0] * 1024
    vector[index] = 1.0
    return vector


def _case(signature: str, root_cause: str, outcome: str = "success") -> FailureCaseCreate:
    return FailureCaseCreate(
        error_signature=signature,
        category="环境问题",
        root_cause=root_cause,
        solution="fix",
        outcome=outcome,
        source="manual",
    )


def test_insert_and_search(tmp_path):
    store = CaseStore(tmp_path / "cases.db")
    store.init_schema()
    store.insert_case(_case("mysql down", "MySQL 容器停止"), _vec(0))
    store.insert_case(_case("wrong password", "MySQL 密码错误"), _vec(1))

    hits = store.search_similar(_vec(0), top_k=1)
    assert hits[0].root_cause == "MySQL 容器停止"
    assert hits[0].similarity > 0.99


def test_only_successful_filter(tmp_path):
    store = CaseStore(tmp_path / "cases.db")
    store.init_schema()
    store.insert_case(_case("failed case", "失败案例", outcome="failed"), _vec(0))
    store.insert_case(_case("success case", "成功案例", outcome="success"), _vec(0))

    hits = store.search_similar(_vec(0), top_k=2, only_successful=True)
    assert hits
    assert all(hit.outcome == "success" for hit in hits)
