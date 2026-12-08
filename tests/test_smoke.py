"""L0 冒烟：脚本能不能起来。

这一层只回答一个问题：**代码是否处于可运行状态**。
不验行为、不验规则，抓的是语法错、import 漏同步、argparse 定义错、
`__main__` 分支写错——这类错误会让脚本直接崩，与规则对错无关。

跑一次不到 2 秒，应该在每次改完代码后无条件先跑。
"""
from __future__ import annotations

import pytest

from conftest import SCRIPTS_DIR, all_scripts

# 三个下划线开头的是库模块，没有命令行入口，只测能否 import 与编译
LIB_MODULES = ("_common.py", "_note.py", "_trace.py")


def _cli_scripts() -> list[str]:
    return [p.name for p in all_scripts() if p.name not in LIB_MODULES]


def test_scripts_dir_exists():
    assert SCRIPTS_DIR.is_dir(), f"技能脚本目录不存在：{SCRIPTS_DIR}"


@pytest.mark.parametrize("name", [p.name for p in all_scripts()])
def test_compiles(name: str):
    """每个脚本都要能编译。语法错在这里就该被拦住，而不是等到用户跑。

    用内置 ``compile()`` 而不是 ``py_compile.compile()``：后者会把 ``.pyc``
    写进 ``scripts/__pycache__``。只读检出、CI 只读挂载、带写入过滤的沙箱里，
    那一步都会因为「不能新建文件」而失败——报出来的是环境权限错误，会把真正的
    语法错误盖掉。这条测试要证明的是**源码能被编译**，不是字节码能落盘。
    """
    path = SCRIPTS_DIR / name
    compile(path.read_text(encoding="utf-8"), str(path), "exec")


@pytest.mark.parametrize("name", _cli_scripts())
def test_help_exits_zero(name: str, run_script):
    """每个 CLI 的 `--help` 都要正常退出。

    走子进程而不是 import，因为要覆盖用户真正敲的那个入口。
    argparse 冲突、required 参数写错、`__main__` 里少一行 sys.exit，
    这些在 import 阶段都看不出来。
    """
    r = run_script(name, "--help", timeout=30)
    assert r.returncode == 0, (
        f"{name} --help 退出码 {r.returncode}\n"
        f"stdout: {r.stdout[:800]}\nstderr: {r.stderr[:800]}"
    )
    assert "usage" in (r.stdout + r.stderr).lower(), f"{name} --help 没有输出 usage"


@pytest.mark.parametrize("name", LIB_MODULES)
def test_lib_importable(name: str):
    """库模块要能被 import，且不产生副作用。"""
    __import__(name[:-3])


def test_no_stray_output_dir_requirement():
    """脚本目录里不应出现被误提交的运行产物。

    `__pycache__` 是编译缓存，允许；除此之外的 .json/.csv/.png 出现在
    scripts/ 下说明有脚本把输出写回了技能目录。
    """
    strays = [
        p.name
        for p in SCRIPTS_DIR.iterdir()
        if p.is_file() and p.suffix in (".json", ".csv", ".png", ".jpg", ".md")
    ]
    assert not strays, f"scripts/ 下出现了疑似运行产物：{strays}"
