"""L1 公共设施：`_parse_env_file` / `mask_secret` / `output_size`。

`.env` 解析错会污染**所有**脚本（渲染模式、工作目录、输出尺寸都从这里来），
而且是静默的——多带一个引号、少剥一段注释，症状表现为「配置不生效」而不是报错。

`mask_secret` 只测「不泄露明文」，不测具体格式：格式可变，不泄露不可变。
"""
from __future__ import annotations

import pytest

from _common import DEFAULT_HEIGHT, DEFAULT_WIDTH, _parse_env_file, mask_secret, output_size


@pytest.fixture
def env_file(tmp_path):
    """写一份 .env 并返回路径。用 tmp_path，不碰仓库里的真实 .env。"""

    def _make(text: str):
        p = tmp_path / ".env"
        p.write_text(text, encoding="utf-8")
        return p

    return _make


# ─────────────────────────── _parse_env_file ───────────────────────────


def test_env_basic(env_file):
    d = _parse_env_file(env_file("RENDER_MODE=native\nOUTPUT_WIDTH=1242\n"))
    assert d == {"RENDER_MODE": "native", "OUTPUT_WIDTH": "1242"}


def test_env_skips_comments_and_blanks(env_file):
    """注释行与空行不产生键。注释里出现 `=` 也不能被当成配置。"""
    d = _parse_env_file(env_file("# RENDER_MODE=native\n\n   \nKEY=v\n"))
    assert d == {"KEY": "v"}
    assert "RENDER_MODE" not in d


def test_env_double_quotes_stripped(env_file):
    """引号会剥掉，所以路径里有空格也能带引号写。"""
    d = _parse_env_file(env_file('IMAGE_PASSAGE_WORKDIR="/abs/path with space"\n'))
    assert d["IMAGE_PASSAGE_WORKDIR"] == "/abs/path with space"


def test_env_single_quotes_stripped(env_file):
    d = _parse_env_file(env_file("KEY='single'\n"))
    assert d["KEY"] == "single"


def test_env_export_prefix_removed(env_file):
    """兼容从 shell 脚本复制过来的 `export KEY=v` 写法。"""
    d = _parse_env_file(env_file("export OUTPUT_HEIGHT=1656\n"))
    assert d.get("OUTPUT_HEIGHT") == "1656"
    assert "export OUTPUT_HEIGHT" not in d


def test_env_inline_comment_stripped(env_file):
    """` #` 之后是注释；但紧贴的 `#`（如 `abc#def`）属于值本身，不能切。"""
    d = _parse_env_file(env_file("A=value # 说明\nB=abc#def\n"))
    assert d["A"] == "value"
    assert d["B"] == "abc#def"


def test_env_value_containing_equals(env_file):
    """值里可以有 `=`（base64、URL 参数都会出现），只在第一个 `=` 处切。"""
    d = _parse_env_file(env_file("TOKEN=abc=def=ghi\n"))
    assert d["TOKEN"] == "abc=def=ghi"


def test_env_empty_value(env_file):
    """空值保留为 `""`——「显式设成空」和「没写」在配置语义上不同。"""
    d = _parse_env_file(env_file("EMPTY=\n"))
    assert d["EMPTY"] == ""


def test_env_spaces_around_key_and_value_trimmed(env_file):
    d = _parse_env_file(env_file("SPACES   =   trimmed   \n"))
    assert d["SPACES"] == "trimmed"


def test_env_no_equals_line_ignored(env_file):
    """没有 `=` 的行直接跳过，不能让解析崩掉。"""
    d = _parse_env_file(env_file("GARBAGE LINE\nKEY=v\n"))
    assert d == {"KEY": "v"}


def test_env_empty_file(env_file):
    assert _parse_env_file(env_file("")) == {}


# ─────────────────────────── mask_secret ───────────────────────────


@pytest.mark.parametrize("secret", ["short", "abcdef123456", "x" * 200])
def test_mask_secret_never_leaks_plaintext(secret: str):
    """掩码里不能出现原始字符。这是唯一不可妥协的一条。"""
    masked = mask_secret(secret)
    assert secret not in masked
    assert secret[:4] not in masked


def test_mask_secret_reports_length():
    """长度可以暴露——它有助于判断「是不是粘错了」，不算敏感。"""
    assert str(len("abcdef123456")) in mask_secret("abcdef123456")


@pytest.mark.parametrize("value", ["", None])
def test_mask_secret_unset(value):
    assert "未设置" in mask_secret(value)


# ─────────────────────────── output_size ───────────────────────────


def test_output_size_default():
    """没有配置时用默认尺寸，且默认值必须是 3:4（1242×1656）。"""
    w, h = output_size({})
    assert (w, h) == (DEFAULT_WIDTH, DEFAULT_HEIGHT)
    assert abs(w / h - 3 / 4) < 0.01


def test_output_size_override():
    assert output_size({"OUTPUT_WIDTH": "1024", "OUTPUT_HEIGHT": "1365"}) == (1024, 1365)


@pytest.mark.parametrize(
    "env",
    [
        {"OUTPUT_WIDTH": "abc", "OUTPUT_HEIGHT": "1656"},
        {"OUTPUT_WIDTH": "", "OUTPUT_HEIGHT": "1656"},
        {"OUTPUT_WIDTH": "1242"},
    ],
)
def test_output_size_bad_value_falls_back_to_default(env):
    """配置写错时退回默认值，不抛异常。

    画布尺寸错不会让脚本崩，只会让成品比例不对——
    所以这里选择静默兜底而不是报错，但兜底必须是真的默认值。
    """
    assert output_size(env) == (DEFAULT_WIDTH, DEFAULT_HEIGHT)
