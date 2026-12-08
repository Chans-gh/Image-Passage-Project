"""测试公共设施：把技能脚本目录放进 sys.path，供各测试模块直接 import。

脚本之间用 `from _common import ...` 这种同目录裸导入，不是包结构，
所以测试侧也必须按同样方式挂路径——否则 import 阶段就会失败。

**不复制脚本内容到测试里。** 测的必须是仓库里正在跑的那份代码；
复制一份就成了「测我自己写的副本」，改了源码测试照样绿。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "image-passage"
SCRIPTS_DIR = SKILL_DIR / "scripts"
TEMPLATES_DIR = SKILL_DIR / "templates"

# 让 `import check_promise` 这种写法成立。放在 conftest 顶层，pytest 收集前就生效。
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def all_scripts() -> list[Path]:
    """仓库里全部技能脚本。不含 requirements.txt 与 __pycache__。"""
    return sorted(p for p in SCRIPTS_DIR.glob("*.py"))


@pytest.fixture(scope="session")
def scripts_dir() -> Path:
    return SCRIPTS_DIR


@pytest.fixture(scope="session")
def templates_dir() -> Path:
    return TEMPLATES_DIR


@pytest.fixture(scope="session")
def run_script():
    """以子进程方式跑一个脚本，返回 CompletedProcess。

    L0 冒烟与 CLI 契约测试用：测的是「用户实际敲命令」这个入口，
    而不是 import 后的函数——argparse 定义错、`__main__` 分支写错，
    只有走子进程才暴露。
    """

    def _run(name: str, *args: str, timeout: int = 60, env: dict | None = None) -> subprocess.CompletedProcess:
        full_env = None
        if env:
            import os

            full_env = {**os.environ, **env}
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / name), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(REPO_ROOT),
            env=full_env,
        )

    return _run
