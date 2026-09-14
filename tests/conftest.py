"""pytest 的根级配置。

这个文件本身"什么也不做"，但放在项目根目录有一个关键作用：
pytest 会把 conftest.py 所在目录加入 sys.path（rootdir 机制），
于是测试文件里才能 `from src.test_ops_agent...` 直接导入项目包。
"""
