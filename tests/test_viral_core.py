"""L1 爆款判定：`parse_num` / `is_numeric` / `ces_weights` / `ces_score`。

CES 是所有热度的唯一标尺：`likes×1 + collects×1 + comments×4 + shares×4`。
权重错一位、缺项被当成 0、约数被当精确值，都会让全库的爆款判定翻转，
而这些错误在终端输出上看起来完全正常。

**本文件最要紧的一条**：缺项必须进 `missing`，不能按 0 计分。
把「看不到」算成「是 0 赞」，会把 `undecided` 说成 `not_viral`——
这正是 `关注×8` 剔除而非置零的同一条理由。
"""
from __future__ import annotations

import pytest

from check_viral import ces_formula, ces_score, ces_weights, is_numeric, parse_num

DEFAULT_WEIGHTS = {"likes": 1.0, "collects": 1.0, "comments": 4.0, "shares": 4.0}


def _weights() -> dict:
    """从代码里取默认权重。

    `ces_score` 的用例用这个而不是上面的常量：常量是「规则声明」，
    用来和代码比对（`test_ces_weights_defaults`）；计分用例必须走**真实链路**，
    否则代码把权重改错了，计分测试用着自己抄对的常量照样绿。
    """
    return ces_weights({})


def _metric(value: str, precision: str = "exact") -> dict:
    return {"value": value, "precision": precision}


# ─────────────────────────── parse_num ───────────────────────────


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("627", 627.0),
        (" 88 ", 88.0),
        ("2,044", 2044.0),          # 千分位逗号
        ("1,234,567", 1234567.0),
        ("24.8K", 24800.0),         # K 结尾
        ("12.0k", 12000.0),
        ("1.2万", 12000.0),         # 万结尾
        ("3W", 30000.0),
        ("10万", 100000.0),
        ("100000+", 100000.0),      # 数字 + 加号
    ],
)
def test_parse_num_formats(raw: str, expected: float):
    """平台上真实出现过的写法都要解析正确。

    刻意不收欧式小数（`24,8K`）：逗号在本函数里一律当千分位剥掉，
    `24,8K` 会被读成 248K。两平台不产生这种写法，不为它加分支。
    """
    assert parse_num(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("10万+", 100000.0),        # 微信底部栏唯一的下限刻度
        ("3.5万+", 35000.0),        # 万 + 加号 + 小数
        ("1.2w+", 12000.0),         # 小写 w + 加号
        ("24.8K+", 24800.0),        # K + 加号
        ("10万＋", 100000.0),        # 全角加号（中文输入法下容易打出来）
    ],
)
def test_parse_num_trailing_plus(raw: str, expected: float):
    """单位后面跟 `+` 也要能解析（D-01，2026-12-07 修）。

    `+` 是平台给的下限刻度，位置有三种：跟单位（`10万+`）、跟数字（`10+`）、
    根本没有。原实现只看末尾是不是单位，`+` 一挡就两个分支都不命中。

    **这五个用例覆盖的是「剥加号」这一步，不是「万」那一步**——
    `1.2w+` 和 `24.8K+` 专门防「只在万分支前面加一行」的改法。
    """
    assert parse_num(raw) == expected


@pytest.mark.parametrize("raw", ["", "  ", "x", "约300", "无", None])
def test_parse_num_rejects_non_numeric(raw):
    """不是数字的返回 None，调用方据此判「没有可算的值」。

    `约300` 返回 None 是对的：约数要靠 `precision` 字段表达，
    值里带「约」说明采集层没归一，不该在这里兜。
    """
    assert parse_num(raw) is None


@pytest.mark.parametrize("raw", ["+", "＋", "万+", "万", "+万", "10万+阅读"])
def test_parse_num_rejects_plus_without_number(raw):
    """剥完 `+` 之后必须还剩数字，否则返回 None。

    剥符号这一步最容易写出「剥完不检查空串」的洞：`"+"` 剥成 `""`，
    若不拦，后面 `float("")` 会抛异常而不是返回 None，调用方没防就崩。
    `10万+阅读` 是对照组——它带 `+` 但 `+` 不在末尾，剥不掉，仍该判 None。
    """
    assert parse_num(raw) is None


def test_parse_num_plus_does_not_change_value():
    """`10万+` 与 `10万` 解析出同一个数——`+` 只表示下限，不改变量级。

    下限语义不在本函数里表达，由记录字段 `precision = approx` 承担
    （`t1_reads` 据此在结论里补「该刻度是下限，实际可能更高」）。
    若哪天有人想在这里区分下限，得先想清楚 `is_numeric` 与 CES 求和怎么跟着改。
    """
    assert parse_num("10万+") == parse_num("10万") == 100000.0


# ─────────────────────────── is_numeric ───────────────────────────


@pytest.mark.parametrize(
    "entry,expected",
    [
        (_metric("627", "exact"), True),
        (_metric("24.8K", "approx"), True),
        (_metric("627", "missing"), False),   # 值像数字但标了 missing → 不可用
        (_metric("x", "exact"), False),       # 值解析不了
        (_metric("", "exact"), False),
        (None, False),
        ({}, False),
    ],
)
def test_is_numeric_gates_on_precision(entry, expected):
    """`precision` 是门控：标了 missing 就不能参与运算，哪怕值是「627」。

    这条把「平台不提供」和「这次没取到」分开——
    前者走 unsupported，后者走 missing，两者都不该被当 0 用。
    """
    assert is_numeric(entry) is expected


# ─────────────────────────── ces_weights ───────────────────────────


def test_ces_weights_defaults():
    """阈值表里没写 weights 时退回默认权重。默认值就是规则本身，改动必须同步 AGENTS.md。"""
    assert ces_weights({}) == DEFAULT_WEIGHTS
    assert ces_weights({"weights": {}}) == DEFAULT_WEIGHTS


def test_ces_weights_from_entry():
    entry = {"weights": {"likes": 1, "collects": 1, "comments": 4, "shares": 4}}
    assert ces_weights(entry) == DEFAULT_WEIGHTS


def test_ces_weights_filters_unknown_keys():
    """不在 INTERACTION_KEYS 里的键要丢弃，否则 `follows×8` 会被偷偷算进总分。"""
    entry = {"weights": {"likes": 1, "collects": 1, "comments": 4, "shares": 4, "follows": 8}}
    assert "follows" not in ces_weights(entry)


def test_ces_weights_all_unknown_falls_back():
    """全是非法键时退回默认值，而不是返回空字典（空字典会让 CES 恒为 0）。"""
    assert ces_weights({"weights": {"follows": 8}}) == DEFAULT_WEIGHTS


# ─────────────────────────── ces_score ───────────────────────────


def test_ces_score_real_case():
    """真实案例：吴宜泽英锦赛（微信）236 赞 / 93 藏 / 12 评 / 400 转。

    236 + 93 + 12×4 + 400×4 = 1977，与手算及线上判定记录一致。
    """
    rec = {
        "metrics": {
            "likes": _metric("236"),
            "collects": _metric("93"),
            "comments": _metric("12"),
            "shares": _metric("400"),
        }
    }
    total, have, missing = ces_score(rec, _weights())
    assert total == 1977.0
    assert set(have) == {"likes", "collects", "comments", "shares"}
    assert missing == []


def test_ces_score_applies_weights():
    """评论与转发权重是 4，不是 1。这条错了整个判定体系就偏了。"""
    rec = {
        "metrics": {
            "likes": _metric("10"),
            "collects": _metric("10"),
            "comments": _metric("10"),
            "shares": _metric("10"),
        }
    }
    total, _, _ = ces_score(rec, _weights())
    assert total == 10 + 10 + 10 * 4 + 10 * 4


def test_ces_score_missing_not_counted_as_zero():
    """缺项进 `missing`，**不参与求和**。

    把缺的收藏按 0 算，会让「没取到」和「真的 0 收藏」变得无法区分，
    于是 `undecided` 被错判成 `not_viral`——闸门就此误关。
    """
    rec = {
        "metrics": {
            "likes": _metric("100"),
            "collects": {"precision": "missing"},
            "comments": _metric("10"),
            "shares": {"precision": "missing"},
        }
    }
    total, have, missing = ces_score(rec, _weights())
    assert total == 100 + 10 * 4          # 只有两项参与
    assert set(have) == {"likes", "comments"}
    assert set(missing) == {"collects", "shares"}


def test_ces_score_all_missing_is_zero_but_reported():
    """全缺时总分 0，但 `have` 为空——调用方靠 `len(have) < 2` 判 U1/U2，
    不会因为总分是 0 就判 `not_viral`。"""
    rec = {"metrics": {k: {"precision": "missing"} for k in _weights()}}
    total, have, missing = ces_score(rec, _weights())
    assert total == 0.0
    assert have == []
    assert len(missing) == 4


def test_ces_score_approx_value_counts_as_lower_bound():
    """约数值照样计入，但精度标 approx——下游据此把结论标成下限，而不是精确值。"""
    rec = {"metrics": {"likes": _metric("24.8K", "approx"), "collects": _metric("100")}}
    total, have, _ = ces_score(rec, _weights())
    assert total == 24800 + 100
    assert "likes" in have


# ─────────────────────────── ces_formula ───────────────────────────


def test_ces_formula_order_and_format():
    """公式串要按 INTERACTION_KEYS 的顺序输出，供报告里引用。"""
    assert ces_formula(DEFAULT_WEIGHTS) == "likes×1 + collects×1 + comments×4 + shares×4"


def test_ces_formula_integer_weights_render_without_decimal():
    """权重 1.0 要渲染成 `1` 而不是 `1.0`，否则输出里满屏小数点。"""
    assert "1.0" not in ces_formula(DEFAULT_WEIGHTS)
    assert "4.0" not in ces_formula(DEFAULT_WEIGHTS)
