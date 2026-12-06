"""代码工具的单元测试：沙箱、读写、替换、测试命令。"""
import pytest

from src.test_ops_agent.agent.code_tools import Workspace, build_code_registry


def test_workspace_rejects_path_escape(tmp_path):
    with pytest.raises(ValueError):
        Workspace(tmp_path).resolve("../outside.txt")


def test_read_replace_and_create(tmp_path):
    (tmp_path / "a.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    registry = build_code_registry(tmp_path)

    content = registry.execute("read_file", {"path": "a.py"})
    assert "return a - b" in content

    result = registry.execute(
        "replace_in_file",
        {"path": "a.py", "old_text": "return a - b", "new_text": "return a + b"},
    )
    assert "已修改" in result
    assert "return a + b" in (tmp_path / "a.py").read_text(encoding="utf-8")

    result = registry.execute("create_file", {"path": "b.py", "content": "x = 1\n"})
    assert "已创建" in result
    assert (tmp_path / "b.py").exists()


def test_write_file_requires_overwrite(tmp_path):
    (tmp_path / "a.txt").write_text("old", encoding="utf-8")
    registry = build_code_registry(tmp_path)

    assert "失败" in registry.execute("write_file", {"path": "a.txt", "content": "new"})
    assert "已写入" in registry.execute(
        "write_file", {"path": "a.txt", "content": "new", "overwrite": True}
    )


def test_sensitive_file_is_blocked(tmp_path):
    (tmp_path / ".env").write_text("LLM_API_KEY=secret\n", encoding="utf-8")
    registry = build_code_registry(tmp_path)

    output = registry.execute("read_file", {"path": ".env"})
    assert "敏感文件" in output


def test_detect_python_prefers_project_venv(tmp_path):
    from src.test_ops_agent.agent.code_tools import detect_python

    venv_python = tmp_path / ".venv" / "Scripts" / "python.exe"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("", encoding="utf-8")
    assert detect_python(tmp_path) == str(venv_python)


def test_git_log_tool(tmp_path):
    from git import Repo

    repo = Repo.init(tmp_path)
    with repo.config_writer() as config:
        config.set_value("user", "name", "tester")
        config.set_value("user", "email", "tester@example.com")
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    repo.index.add(["a.txt"])
    repo.index.commit("initial commit")

    registry = build_code_registry(tmp_path)
    output = registry.execute("git_log", {"limit": 1})
    assert "initial commit" in output


def test_run_tests_whitelist(tmp_path):
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    registry = build_code_registry(tmp_path)

    output = registry.execute("run_tests", {"tool": "pytest"})
    assert "退出码: 0" in output

    rejected = registry.execute("run_tests", {"tool": "rm -rf /"})
    assert "不允许的测试工具" in rejected
