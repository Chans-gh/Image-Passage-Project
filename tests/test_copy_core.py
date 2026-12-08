"""L1 文案取值：`field_value` / `first_line`。

`field_value` 的三态是 v0.11.0 修过的坑，必须钉死：
- 返回 `None` —— 没有这个字段行（旧版整句写法，该退回去读首行）
- 返回 `""`   —— 字段行在但没填（**不能**退回，否则把「- 全文：」的字段名当标题数出 4 字）

把两者混成一个 `""`，空模板的标题就会变成 4 个字，
于是「15 字超 14 字」式的误报接踵而来。
"""
from __future__ import annotations

import pytest

from check_copy import field_value, first_line

NAMES = ("全文", "标题")


# ─────────────────────────── field_value ───────────────────────────


def test_field_present_with_value():
    assert field_value("- 全文：3步清掉相册里的重复照片", NAMES) == "3步清掉相册里的重复照片"


def test_field_present_but_empty_returns_empty_string():
    """字段行在但没填 → `""`（不是 None）。

    这是三态里最容易写错的一档。返回 None 会让调用方退回读首行，
    读到的是字段名本身，字数就错了。
    """
    assert field_value("- 全文：", NAMES) == ""


def test_no_field_line_returns_none():
    """整句直接写在节里（旧版模板）→ None，调用方据此退回 first_line。"""
    assert field_value("3步清掉相册里的重复照片", NAMES) is None


def test_halfwidth_colon_accepted():
    """全角与半角冒号都要认——用户手打时常混用。"""
    assert field_value("- 全文: 三步搞定", NAMES) == "三步搞定"


def test_quotes_stripped():
    """值两侧的引号/书名号要剥掉，否则字数会多算。"""
    assert field_value("- 全文：「三步搞定」", NAMES) == "三步搞定"
    assert field_value('- 全文："三步搞定"', NAMES) == "三步搞定"
    assert field_value("- 全文：'三步搞定'", NAMES) == "三步搞定"


def test_key_not_in_candidates_ignored():
    """候选键名之外的行不取，避免把「- 标签：」误当标题。"""
    assert field_value("- 标签：清理 收纳", NAMES) is None


def test_key_with_trailing_space():
    assert field_value("- 全文 ： 三步", NAMES) == "三步"


def test_first_match_wins():
    """多行同名时取第一条——模板里靠前的才是主字段。"""
    text = "- 全文：第一次\n- 全文：第二次"
    assert field_value(text, NAMES) == "第一次"


def test_value_with_inner_colon_preserved():
    """值里再出现冒号不能被截断。"""
    assert field_value("- 全文：步骤：先分类再删除", NAMES) == "步骤：先分类再删除"


# ─────────────────────────── first_line ───────────────────────────


def test_first_line_skips_blank():
    assert first_line("\n\n  ## 标题  \n正文") == "## 标题"


def test_first_line_empty_text():
    assert first_line("") == ""


def test_first_line_only_blank():
    assert first_line("\n\n   \n") == ""


def test_first_line_strips_indent():
    assert first_line("   缩进的内容") == "缩进的内容"


# ─────────────────────── 未用「」标注的行（text-unmarked） ───────────────────────
#
# 原来的盲区：`## 上图文字` 里一行没写「」，整行进 unmarked，只报一句 info
# 「无法检查」就放过去了——`- 底部小字：这是全网最好的收纳方法` 里的「最好」
# 一个字都没拦住。能查的（合规词）必须照查，查不了的（字数、跨来源比对）才说查不了。


def _collect():
    """收集 add() 的调用，供 check_pages 直接调用时断言。"""
    issues: list[dict] = []

    def add(level: str, kind: str, detail: str) -> None:
        issues.append({"level": level, "type": kind, "detail": detail})

    return issues, add


def _pages(*, lines=(), unmarked=(), no_text=False):
    return [{"page": "P01", "lines": list(lines), "unmarked": list(unmarked),
             "found": True, "no_text": no_text}]


def test_unmarked_is_warning_not_info():
    """未标注是 warning：它意味着这行字没进入任何结构化检查，需要人看一眼。"""
    from check_copy import check_pages
    from pathlib import Path
    issues, add = _collect()
    check_pages("spec-dir", Path("x"), _pages(unmarked=[{"level": "页码", "raw": "页码：2 / 2"}]),
                add, commercial=False, profile=None)
    unmarked = [i for i in issues if i["type"] == "text-unmarked"]
    assert len(unmarked) == 1
    assert unmarked[0]["level"] == "warning"


def test_unmarked_text_still_checked_for_absolute_words():
    """核心修复：未标注行里的绝对化用语照样要被查出来并定位到那一行。"""
    from check_copy import check_pages
    from pathlib import Path
    issues, add = _collect()
    check_pages("spec-dir", Path("x"),
                _pages(unmarked=[{"level": "底部小字", "raw": "底部小字：这是全网最好的收纳方法"}]),
                add, commercial=False, profile=None)
    abs_hits = [i for i in issues if i["type"] == "text-absolute"]
    assert abs_hits, "未标注行里的「最好」必须被查到"
    assert "底部小字" in abs_hits[0]["detail"]
    assert "未标注" in abs_hits[0]["detail"], "定位要说明这是未标注的那一行"


def test_unmarked_violation_is_error_when_commercial():
    """商业合作下绝对化是 error——未标注行与标注行同等待遇，不能因为没写「」就降格。"""
    from check_copy import check_pages
    from pathlib import Path
    issues, add = _collect()
    check_pages("spec-dir", Path("x"),
                _pages(unmarked=[{"level": "底部小字", "raw": "底部小字：这是全网最好的收纳方法"}]),
                add, commercial=True, profile=None)
    assert [i["level"] for i in issues if i["type"] == "text-absolute"] == ["error"]


def test_fully_marked_page_has_no_unmarked_warning():
    """正常写法不能误伤：全部用「」标注时一条 text-unmarked 都不该有。"""
    from check_copy import check_pages
    from pathlib import Path
    issues, add = _collect()
    check_pages("spec-dir", Path("x"),
                _pages(lines=[{"level": "主标题", "text": "黄叶先别急着浇水", "count": 8}]),
                add, commercial=False, profile=None)
    assert not [i for i in issues if i["type"] == "text-unmarked"]


def test_unmarked_does_not_count_toward_total():
    """未标注行不计入字数——分不清哪部分是图上文字、哪部分是说明，只能不算。"""
    from check_copy import check_pages
    from pathlib import Path
    issues, add = _collect()
    check_pages("spec-dir", Path("x"),
                _pages(lines=[{"level": "主标题", "text": "黄叶先别急着浇水", "count": 8}],
                       unmarked=[{"level": "底部小字", "raw": "底部小字：这是全网最好的收纳方法"}]),
                add, commercial=False, profile=None)
    counts = [i for i in issues if i["type"] == "text-count"]
    assert counts and "共 8 字" in counts[0]["detail"]


# ─────────────────────────── level_of 的无「」分支 ───────────────────────────


@pytest.mark.parametrize("line,expected", [
    ("- 主标题：「黄叶先别急着浇水」", "主标题"),
    ("- 底部小字：内容没加引号", "底部小字"),
    ("页码：2 / 2", "页码"),
    ("- 无", "无"),
    ("- ：", "（未标层级）"),
])
def test_level_of_takes_name_before_colon_without_quotes(line, expected):
    """没「」时按第一个冒号切。否则整行都成层级名，提示读成「的「底部小字：内容」未标注」。

    `- 无` 这类只有词没有冒号的行，整个词就是层级名——不要在这里硬凑「（未标层级）」，
    否则提示会丢掉用户实际写的那个词。
    """
    from check_copy import level_of
    assert level_of(line) == expected


def test_plan_empty_not_reported_when_unmarked_lines_exist():
    """判空要看 unmarked。

    只判 lines 会让同一页同时出现「上图文字是空的」（error）和
    「有一行没标「」」（warning）——用户明明写了字，却被说成空的，两条自相矛盾。
    """
    from check_copy import plan_pages
    from pathlib import Path
    import tempfile
    md = ("## 逐页策划\n\n### P01｜封面\n\n- 上图文字：三步搞定\n")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "plan.md"
        p.write_text(md, encoding="utf-8")
        issues, add = _collect()
        pages = plan_pages(p, add)
    assert not [i for i in issues if i["type"] == "plan-empty"], "有裸行就不能报「是空的」"
    # plan_pages 只收集不报告，text-unmarked 由 check_pages 出；这里核收集结果
    assert pages[0]["unmarked"], "这行应当被收进 unmarked 交给 check_pages 报警告"


def test_plan_empty_still_reported_when_truly_empty():
    """真空白仍要报 error——放宽判空不能把真空页一起放过。"""
    from check_copy import plan_pages
    from pathlib import Path
    import tempfile
    md = ("## 逐页策划\n\n### P01｜封面\n\n- 上图文字：\n- 页码：不显示\n")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "plan.md"
        p.write_text(md, encoding="utf-8")
        issues, add = _collect()
        plan_pages(p, add)
    assert [i for i in issues if i["type"] == "plan-empty"]


# ─────────────────── compare_sources 三档判定（text-mismatch） ───────────────────
#
# 原来逐条相等就报 error。真实项目实测：7 页报 6 个 error，逐页核对只有 2 页是真差异，
# 另外 4 页分别是「spec 补了来源条和页码」「一句话被断成两行」「01 丁俊晖 被拆成两条」。
# **误拦比漏提示更糟**——用户会被逼着改本来正确的内容。


def _src(page, texts, kind="plan"):
    return {"kind": kind, "path": "x",
            "pages": [{"page": page,
                       "lines": [{"level": "正文", "text": t, "count": len(t)} for t in texts],
                       "unmarked": [], "no_text": False}]}


def _cmp(plan_texts, spec_texts):
    from check_copy import compare_sources
    issues, add = _collect()
    compare_sources(_src("P01", plan_texts, "plan"), _src("P01", spec_texts, "spec-dir"), add)
    return issues


def test_identical_sources_report_nothing():
    """完全一致时一条 issue 都不该有——包括 info。"""
    assert _cmp(["甲", "乙"], ["甲", "乙"]) == []


def test_supplementary_source_line_is_info_not_error():
    """spec 补「来源：…」与「2 / 7」是合法的：图上本来就该有这一行。

    plan.md 的来源写在「来源条 / 示例标记」另一个字段里，不该算漏抄。
    """
    issues = _cmp(["正文一"], ["正文一", "来源：红星新闻", "2 / 7"])
    assert [i["level"] for i in issues] == ["info"]
    assert issues[0]["type"] == "text-supplement"
    assert "2 条" in issues[0]["detail"]


def test_line_break_is_info_not_error():
    """一句话被断成两行 → 内容相同，只是排版不同，不拦交付。"""
    issues = _cmp(["今天一开始状态太糟糕了"], ["今天一开始", "状态太糟糕了"])
    assert [i["level"] for i in issues] == ["info"]
    assert issues[0]["type"] == "text-layout"


def test_number_split_is_info_not_error():
    """`01 丁俊晖` 拆成 `01` + `丁俊晖` → 去标点后字符流相等。"""
    issues = _cmp(["01 丁俊晖"], ["01", "丁俊晖"])
    assert [i["level"] for i in issues] == ["info"]


def test_comma_and_arrow_ignored():
    """标点与箭头不算内容差异：`0-2 → 2-2` 与四个分开的节点是同一批字。"""
    issues = _cmp(["0-2 → 2-2 → 4-4"],
                  ["0-2", "2-2", "4-4"])
    assert [i["level"] for i in issues] == ["info"]


def test_spec_extra_sentence_is_error_and_named():
    """spec 多出一句 plan 没有的正文 → error，并且**点名是哪一句**。"""
    issues = _cmp(["正文一"], ["正文一", "两个人的手感"])
    errors = [i for i in issues if i["level"] == "error"]
    assert len(errors) == 1
    assert errors[0]["type"] == "text-mismatch"
    assert "两个人的手感" in errors[0]["detail"]
    assert "多出" in errors[0]["detail"]


def test_spec_missing_sentence_is_error_and_named():
    """spec 漏抄 → error，说明「漏抄」，与「多出」区分开。"""
    issues = _cmp(["正文一", "只有 plan 有的这句"], ["正文一"])
    errors = [i for i in issues if i["level"] == "error"]
    assert len(errors) == 1
    assert "只有 plan 有的这句" in errors[0]["detail"]
    assert "漏抄" in errors[0]["detail"]


def test_both_sides_differ_lists_both():
    """两边各有实质差异时，两栏都要列出来，不能只报一边。"""
    issues = _cmp(["plan 独有"], ["spec 独有"])
    detail = [i for i in issues if i["level"] == "error"][0]["detail"]
    assert "plan 独有" in detail and "漏抄" in detail
    assert "spec 独有" in detail and "多出" in detail


def test_supplement_plus_real_difference_keeps_error():
    """补充和真差异同时存在时，不能因为「有补充」就整体降级成 info。

    这是最容易被误实现的组合：先看到来源条就放行，真差异跟着一起漏了。
    """
    issues = _cmp(["正文一"], ["正文一", "来源：某媒体", "多写的这句"])
    assert [i["level"] for i in issues].count("error") == 1
    assert "多写的这句" in [i for i in issues if i["level"] == "error"][0]["detail"]


def test_empty_both_sides_is_not_a_mismatch():
    """两边都空不算差异——空页是 text-none / plan-empty 的职责，别在这里重复报。"""
    assert _cmp([], []) == []


# ─────────────────────── 嵌套引号的提取（extract_quotes） ───────────────────────
#
# 非贪婪正则 `「(.*?)」` 会在第一个 `」` 截断。实测一份真实项目的
# `「职业生涯第六座「三大赛」冠军」` 被取成 `职业生涯第六座「三大赛`，
# 丢了 `」冠军`——字数少算，画面上也会真少这三个字。


@pytest.mark.parametrize("line,expected", [
    # 普通情形不能受影响
    ("- 主标题：「黄叶先别急着浇水」", ["黄叶先别急着浇水"]),
    ("- 条目 1：「抢着比惨」「你说累，他立刻说自己更累。」",
     ["抢着比惨", "你说累，他立刻说自己更累。"]),
    # 嵌套：内层引号要原样留在文字里，因为图上就是要显示成引号
    ("- 副标题：「职业生涯第六座「三大赛」冠军」", ["职业生涯第六座「三大赛」冠军"]),
    # 嵌套 + 多条混排（真实项目的写法）
    ("大数字「10-6」／副「职业生涯第六座「三大赛」冠军」／注「吴宜泽 亚军」",
     ["10-6", "职业生涯第六座「三大赛」冠军", "吴宜泽 亚军"]),
    # 正文里的引号（不是层级标记，但同样要成对处理）
    ("- 条目 2：「话没说完他就接「我知道」，你不知道他到底听没听。」",
     ["话没说完他就接「我知道」，你不知道他到底听没听。"]),
    ("- 主标题：「」", [""]),
    ("- 主标题：没有引号", []),
])
def test_extract_quotes(line, expected):
    from check_copy import extract_quotes
    assert extract_quotes(line) == expected


def test_extract_quotes_keeps_unbalanced_quote_in_text():
    """只有一个「时，后面的字仍被收集——不要因为不配对就整条丢掉。"""
    from check_copy import extract_quotes
    assert extract_quotes("- 主标题：「没写完") == ["没写完"]
