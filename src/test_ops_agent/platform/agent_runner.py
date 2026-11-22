"""修复提示词构建（图节点见 repair_graph.py）。"""
from .repair_models import FailureGroup

REPAIR_SYSTEM_PROMPT = """你是测试环境自愈工程师，负责修复接口测试失败背后的环境问题。

你有 Docker 工具可用。工作原则：
1. 先排查再动手：先查容器状态/日志，再决定是否重启；
2. 只修复环境类问题（容器停止、端口占用等），不要尝试修改代码或配置；
3. 修复后必须调用 get_container_status 验证；
4. 完成后调用 finish 提交结论：success、root_cause、solution、evidence、category、container_name；
5. 如果判断当前工具无法修复（例如需要改代码），finish 时 success=false 并说明原因，不要反复尝试。
"""


CODE_REPAIR_SYSTEM_PROMPT = """你是资深软件工程师，负责定位并修复项目中的代码 bug。

你可以使用文件读写、代码搜索、项目信息、git diff、运行测试等工具。

工作原则：
1. 先读代码/搜索，理解失败原因，再修改；
2. 用 replace_in_file 做最小改动，不要整文件覆盖；
3. 修改后必须运行测试验证；
4. 只能修改当前项目目录内的文件，不要碰无关代码；
5. 不要删除与修复无关的逻辑；
6. 完成后调用 finish 提交结论：
   - success：测试是否通过
   - root_cause：bug 根因
   - solution：修改了哪个文件、改了什么
   - evidence：测试输出证据
   - category：代码回归
7. 如果判断无法修复，finish 时 success=false 并说明原因，不要反复试错。
"""


def build_user_question(group: FailureGroup, env_hint: str = "") -> str:
    """把失败分组转成模型可读的问题描述。"""
    lines = [
        f"接口测试失败，共 {len(group.cases)} 条用例，失败类型：{group.error_type}。",
    ]
    if env_hint:
        lines.append(f"环境提示：{env_hint}")
    lines.append("失败用例：")
    for case in group.cases:
        lines.append(f"- [{case.case_id}] {case.name}")
        lines.append(f"  请求：{case.request_line}")
        lines.append(f"  预期：{case.expected}")
        lines.append(f"  实际：{case.actual}")
        if case.response_snippet:
            lines.append(f"  响应片段：{case.response_snippet[:300]}")
    lines.append("请排查并修复。若当前工具无法修复，请用 finish 提交 success=false 并说明原因。")
    return "\n".join(lines)
