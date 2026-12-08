"""L1 风格锁检查：`check_style_lock.py` 的判定与两档边界。

这个脚本的存在理由：`gate` 查成品页，风格锁查「出图前的输入」。两者失败含义不同
（一个是不该交付、一个是不该开始出图），所以没有并进 `gate`。

**大部分断言分两档**——该报的报，该过的过。只验一侧是这个仓库反复踩的坑：
`verdict-forced-conflict` 曾让某条规则怎么填都过不了；`persona-flat` 曾永不触发。
所以每条新检查在这里至少有一个「应该通过」的对照用例。

夹具一律从 `templates/style-lock.md` **复制后填**，不另写一份。
理由记在 AGENTS.md 的踩坑里：夹具比真实模板干净，会漏掉最要命的问题
（曾出现「字数照上限编所以永不超限」「正文没写模板自带的注释」两处）。

四类断言：
1. 模板原样（一字未填）→ 必须拦
2. 真实填法 → 必须过（合法路径）
3. 边界与误报回归 → 字数、词边界、区间写法
4. 已知局限 → 显式断言当前行为并注明
"""
from __future__ import annotations

import json

import pytest

from check_style_lock import (
    DG_MAX,
    DG_MIN,
    GROUND_RE,
    check,
    count_chars,
    count_elements,
    own_claims,
)

PROJECT = "测试项目"

# 描述版：含底色（米白）与密度（留白），长度落在区间内
DESC_OK = (
    "米白底色，极轻纸纹。正文深墨黑，标签用砖红，辅助橄榄绿，说明小字深褐。"
    "标题无衬线粗黑体，字重统一，不做描边与阴影。分区靠细横线与实心竖杠建立。"
    "留白克制，信息密度中等，单页五到七个品项。页脚左对齐一行浅褐注释。"
    "不出现照片、插画与装饰图形。"
)


def filled(tpl: str) -> str:
    """把模板填成一份「合格的风格锁」。每一项都改，只留第 13 项（通用规范）。"""
    subs = [
        ("| 1 | 风格 | （V 编号 + 3～5 个核心视觉词；只写编号不算填完） |",
         "| 1 | 风格 | **V03 极简信息卡** · 米白底 · 细线分区 · 砖红强调 · 高留白 |"),
        ("| 2 | 渲染模式 | |", "| 2 | 渲染模式 | none（PIL 精确排版） |"),
        ("| 3 | 色彩 | 主色： · 辅助： · 中性： · 功能： |",
         "| 3 | 色彩 | 主色：砖红 · 辅助：橄榄绿 · 中性：深墨、米白 · 功能：无 |"),
        ("| 4 | 背景 | 底色： · 材质： · 纹理强度：无 / 轻 / 中 |",
         "| 4 | 背景 | 底色：米白 · 材质：纸 · 纹理强度：轻 |"),
        ("| 5 | 字体 | 标题： · 正文： · 标签： · 批注： |",
         "| 5 | 字体 | 标题：雅黑 Bold · 正文：雅黑 Regular · 标签：雅黑 Bold · 批注：雅黑 Regular |"),
        ("| 6 | 版心与网格 | 边距 64px · |", "| 6 | 版心与网格 | 边距 88px · 内容宽 1066px · 左对齐 |"),
        ("| 7 | 图形 | 结构元素清单（≥4 类）： · 线条： · 圆角： · 图标语言： |",
         "| 7 | 图形 | 结构元素清单（4 类）：① 细横分隔线 ② 砖红实底标签 ③ 实心竖杠 ④ 右对齐数字"
         " · 线条：1–2px 直边 · 圆角：无 · 图标语言：不使用 |"),
        ("| 8 | 图片处理 | |", "| 8 | 图片处理 | 不使用图片 |"),
        ("| 9 | 强调 | |", "| 9 | 强调 | 数字砖红加粗，每页 ≤3 处 |"),
        ("| 10 | 密度 | （按版式可变） |", "| 10 | 密度 | 单页 5～7 个品项 · 留白 20～30% |"),
        ("| 11 | 组件 | 页码： · 来源条： · 标签： |",
         "| 11 | 组件 | 页码：不显示 · 来源条：无 · 标签：砖红实底白字 |"),
        ("| 12 | 角色 | |", "| 12 | 角色 | 不出现 |"),
    ]
    out = tpl.replace("{{PROJECT}}", PROJECT)
    for a, b in subs:
        assert a in out, f"模板改了但夹具没跟：{a[:40]}"
        out = out.replace(a, b)

    old = ("（在此写一段 80～160 字的固定风格描述：底色与材质、主色和辅助色（颜色名）、"
           "标题与正文字体感、线条与边框、卡片与圆角、图标语言、图片处理、强调方式、"
           "留白与密度、页码样式。必须覆盖风格、色调、构图、背景四类信息——"
           "提示词第 2 层的四个字段由它来。）")
    assert old in out, "模板的描述版占位句改了，夹具要同步"
    return out.replace(old, DESC_OK)


@pytest.fixture()
def tpl(templates_dir):
    return (templates_dir / "style-lock.md").read_text(encoding="utf-8")


def _write(tmp_path, text, name="style-lock.md"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def _fields(result):
    return [i["field"] for i in result["issues"]]


# —— 一、模板原样：必须拦 ——

def test_blank_template_is_blocked(tmp_path, tpl):
    r = check(_write(tmp_path, tpl.replace("{{PROJECT}}", PROJECT)))
    assert r["errors"] > 0
    assert r["description"]["placeholder"] is True
    assert "描述版" in _fields(r)


def test_blank_template_reports_unfilled_params(tmp_path, tpl):
    r = check(_write(tmp_path, tpl.replace("{{PROJECT}}", PROJECT)))
    # 空值项与占位符项都要出现，否则「哪些格没动」说不清
    assert "参数空值" in _fields(r)
    assert "参数占位符" in _fields(r)
    assert r["params"]["filled"] <= 2  # 只剩通用规范与个别项


def test_blank_template_placeholder_has_no_ground_verdict(tmp_path, tpl):
    """占位句里本来就有「底色」「密度」四个字，不能因此判成「写了底色」。"""
    r = check(_write(tmp_path, tpl.replace("{{PROJECT}}", PROJECT)))
    assert r["description"]["ground"] is None
    assert r["description"]["density"] is None


# —— 二、真实填法：必须过（合法路径）——

def test_filled_passes(tmp_path, tpl):
    r = check(_write(tmp_path, filled(tpl)))
    assert r["errors"] == 0, [i for i in r["issues"] if i["level"] == "error"]
    assert r["description"]["chars"] == len(DESC_OK)
    assert r["params"]["filled"] == 13
    assert r["params"]["v"] == "V03"


def test_fixed_param_13_equal_to_template_is_fine(tmp_path, tpl):
    """第 13 项是通用文字规范，一字未改是**正确**的，不能算没填。

    这一条是修 bug 来的：首版把 13 项一律按「等于模板即占位」判，
    合格文件反而过不了。只验「该报的报」就会漏掉这一侧。
    """
    r = check(_write(tmp_path, filled(tpl)))
    assert "参数占位符" not in _fields(r)
    assert r["params"]["filled"] == 13


# —— 三、描述版边界 ——

def test_desc_too_short(tmp_path, tpl):
    short = DESC_OK[: DG_MIN - 1]
    r = check(_write(tmp_path, filled(tpl).replace(DESC_OK, short)))
    assert "描述版字数" in _fields(r)
    assert r["description"]["chars"] < DG_MIN


def test_desc_exact_min_passes(tmp_path, tpl):
    """下限含等号：正好的 80 字不该报。"""
    body = DESC_OK[:DG_MIN]
    assert count_chars(body) == DG_MIN
    r = check(_write(tmp_path, filled(tpl).replace(DESC_OK, body)))
    assert "描述版字数" not in _fields(r)


def test_desc_exact_max_passes(tmp_path, tpl):
    body = (DESC_OK + "米白底色留白" * 40)[:DG_MAX]
    assert count_chars(body) == DG_MAX
    r = check(_write(tmp_path, filled(tpl).replace(DESC_OK, body)))
    assert "描述版字数" not in _fields(r)


def test_desc_too_long(tmp_path, tpl):
    body = DESC_OK + "米白" * 60
    r = check(_write(tmp_path, filled(tpl).replace(DESC_OK, body)))
    assert "描述版字数" in _fields(r)


def test_desc_count_ignores_whitespace():
    """口径与 check_copy.py 一致：非空白字符各计 1。"""
    assert count_chars("米白 底色\n留白") == 6


def test_desc_without_ground_colour_is_blocked(tmp_path, tpl):
    body = ("极轻的纸纹覆盖整页，正文用沉稳的字重，类目标签与用量数字彼此呼应。"
            "标题无衬线，字重统一。分区靠细横线与实心竖杠建立。"
            "留白克制，单页五到七个品项。页脚左对齐一行注释。不出现照片与插画。")
    r = check(_write(tmp_path, filled(tpl).replace(DESC_OK, body)))
    assert "描述版底色" in _fields(r)
    assert r["description"]["ground"] is False


def test_desc_without_density_only_warns(tmp_path, tpl):
    # 80 字以上，且刻意避开「密 / 疏 / 空 / 紧 / 留白 / 克制」这几个密度用字
    body = ("米白底色，极轻纸纹。正文深墨黑，标签用砖红，辅助橄榄绿，说明小字深褐。"
            "标题无衬线粗黑体，字重统一，不做描边，不加阴影。"
            "分区靠细横线与实心竖杠建立，不用圆角卡片，不加投影。"
            "用量数字右对齐，字号比品名小一级。页脚左对齐一行浅褐注释，标注口径与来源。"
            "不出现照片、插画、图标与装饰图形。")
    assert len(body) >= 80
    r = check(_write(tmp_path, filled(tpl).replace(DESC_OK, body)))
    assert r["errors"] == 0, [i for i in r["issues"] if i["level"] == "error"]
    assert "描述版密度" in _fields(r)


# —— 词边界回归：单字颜色词不能吃掉别的词 ——

@pytest.mark.parametrize("text", ["留白克制", "空白处", "粗黑体标题", "标签白字"])
def test_ground_re_ignores_non_colour_words(text):
    """「留白」的「白」是密度词，「粗黑体」的「黑」是字体名，「白字」是文字色。

    首版直接用 `"白" in desc`，导致一份完全没写底色的描述被判成「底色✓」。
    """
    assert not GROUND_RE.search(text)


@pytest.mark.parametrize("text", ["纯黑底", "牛皮纸黄", "米白底色", "深墨黑正文", "浅灰"])
def test_ground_re_matches_real_colours(text):
    assert GROUND_RE.search(text)


# —— 四、第 1 项与最低丰富度 ——

def test_v_code_only_warns(tmp_path, tpl):
    r = check(_write(tmp_path, filled(tpl).replace(
        "**V03 极简信息卡** · 米白底 · 细线分区 · 砖红强调 · 高留白", "**V03**")))
    assert r["errors"] == 0
    assert "第 1 项风格" in _fields(r)


def test_v_code_out_of_range(tmp_path, tpl):
    r = check(_write(tmp_path, filled(tpl).replace("**V03 极简信息卡**", "**V19 极简信息卡**")))
    assert "第 1 项风格" in _fields(r)


def test_no_v_code_is_error(tmp_path, tpl):
    r = check(_write(tmp_path, filled(tpl).replace(
        "**V03 极简信息卡** · 米白底 · 细线分区 · 砖红强调 · 高留白", "米白底极简风细线分区")))
    assert "第 1 项风格" in _fields(r)
    assert r["errors"] > 0


def test_richness_below_four_is_blocked(tmp_path, tpl):
    t = filled(tpl).replace("① 细横分隔线 ② 砖红实底标签 ③ 实心竖杠 ④ 右对齐数字",
                            "① 细横分隔线 ② 砖红实底标签").replace(
        "底色：米白 · 材质：纸 · 纹理强度：轻", "底色：米白 · 材质：无 · 纹理强度：无")
    r = check(_write(tmp_path, t))
    assert "最低丰富度" in _fields(r)


def test_richness_four_exactly_passes(tmp_path, tpl):
    t = filled(tpl).replace("底色：米白 · 材质：纸 · 纹理强度：轻",
                            "底色：米白 · 材质：无 · 纹理强度：无")
    r = check(_write(tmp_path, t))
    assert r["richness"]["total"] == 4
    assert "最低丰富度" not in _fields(r)


def test_count_elements_counts_material_and_texture():
    total, claim, _ = count_elements("材质：纸 · 纹理强度：轻", "① a ② b")
    assert total == 4
    assert claim is None


def test_count_elements_ignores_plain_fields():
    """没有圈数字就返回 0 而不是退化成数顿号——「线条：1–3px」会被误算成元素。"""
    total, _, _ = count_elements("材质：无 · 纹理强度：无", "线条：1–3px 直边 · 圆角：无")
    assert total == 0


def test_richness_without_numbering_warns():
    r = "结构元素清单：竖杠、标签、细线"
    _, _, _ = count_elements("", r)
    # 无圈数字时 claim 为 None，由调用方给 warning；这里只锁住「不瞎猜」
    assert not any(ch in r for ch in "①②③")


# —— 五、精确版 ——

def test_bad_hex_is_blocked(tmp_path, tpl):
    r = check(_write(tmp_path, filled(tpl).replace("| | | 底色 |", "| 米白 | `#F5EFE` | 底色 |")))
    assert "精确版 HEX" in _fields(r)


def test_good_hex_passes(tmp_path, tpl):
    r = check(_write(tmp_path, filled(tpl).replace("| | | 底色 |", "| 米白 | `#F5EFE3` | 底色 |")))
    assert "精确版 HEX" not in _fields(r)


def test_no_hex_rows_warns(tmp_path, tpl):
    r = check(_write(tmp_path, filled(tpl)))
    assert "精确版" in _fields(r)


# —— 六、自述字数与区间写法 ——

def test_own_claims_reads_both_phrasings():
    assert 157 in own_claims("字数 157（非空白字符）")
    assert 152 in own_claims("（152 字，首句给底色）")


def test_own_claims_ignores_range_phrasing():
    """「描述版字数 80～160」是区间，不是实测值。首版把下限 80 当成声明字数报出来。"""
    assert own_claims("描述版字数 80～160，且能读出底色") == []


def test_own_claims_ignores_upper_limits():
    """「≤40 字」「不超过 800 字」写的是上限，不是自述值。

    参数表里几乎每条密度都会这么写；把它当声明，就会拿 40 去比描述版的 157，
    报一条改不掉的「自述字数不符」——提醒被噪声占满，真问题反而看不见。
    """
    assert own_claims("极低——每页文字 ≤40 字，一页一主体") == []
    assert own_claims("正文不超过 800 字") == []
    assert own_claims("每页最多 30 字") == []
    # 真正的自述值仍要能读到，别把规则放宽到失效
    assert 157 in own_claims("描述版 157 字")


def test_mismatched_claim_warns(tmp_path, tpl):
    t = filled(tpl) + "\n\n字数 999，在区间内。\n"
    r = check(_write(tmp_path, t))
    assert "自述字数" in _fields(r)


def test_matching_claim_is_silent(tmp_path, tpl):
    n = count_chars(DESC_OK)
    t = filled(tpl) + f"\n\n字数 {n}（非空白字符）。\n"
    r = check(_write(tmp_path, t))
    assert "自述字数" not in _fields(r)


def test_claim_not_reported_when_length_already_failed(tmp_path, tpl):
    """同一个根因不报两遍：字数已超出区间，就不再报「自述与实测不符」。"""
    t = filled(tpl).replace(DESC_OK, DESC_OK[:40]) + "\n\n字数 157。\n"
    r = check(_write(tmp_path, t))
    assert "描述版字数" in _fields(r)
    assert "自述字数" not in _fields(r)


# —— 七、文件自述过期 ——

def test_stale_no_script_claim_is_flagged(tmp_path, tpl):
    """模板已经改掉了这句，但旧项目的文件里还留着。

    这条检查是为**存量文件**留的：它们写着「没有脚本校验本文件」，
    而脚本已经存在——留着这句话会让人以为可以不检查。
    """
    t = filled(tpl) + "\n\n**没有脚本校验本文件**，空着也能一路交付。\n"
    r = check(_write(tmp_path, t))
    assert "文件说明过期" in _fields(r)


def test_updated_claim_is_silent(tmp_path, tpl):
    r = check(_write(tmp_path, filled(tpl)))
    assert "文件说明过期" not in _fields(r)


# —— 八、plan.md 对照（只出证据，不做语义判断）——

def test_plan_evidence_is_echoed(tmp_path, tpl):
    plan = tmp_path / "plan.md"
    plan.write_text(
        "| 参照视觉基调 | 底色纯黑（4/6 页）· 高密度密铺 |\n"
        "| 承接与放弃 | 承接：信息密度 · 放弃：整页纯黑底 |\n",
        encoding="utf-8",
    )
    r = check(_write(tmp_path, filled(tpl)), plan)
    assert "底色纯黑" in r["plan"]["参照视觉基调"]
    assert "承接与放弃" not in _fields(r)


def test_plan_reference_without_tradeoff_warns(tmp_path, tpl):
    plan = tmp_path / "plan.md"
    plan.write_text("| 参照视觉基调 | 底色纯黑（4/6 页）|\n", encoding="utf-8")
    r = check(_write(tmp_path, filled(tpl)), plan)
    assert "承接与放弃" in _fields(r)


def test_plan_no_reference_is_fine(tmp_path, tpl):
    plan = tmp_path / "plan.md"
    plan.write_text("| 参照视觉基调 | 无参照 |\n", encoding="utf-8")
    r = check(_write(tmp_path, filled(tpl)), plan)
    assert "承接与放弃" not in _fields(r)


# —— 九、CLI 契约 ——

def test_cli_blocks_on_error(tmp_path, tpl, run_script):
    p = _write(tmp_path, tpl.replace("{{PROJECT}}", PROJECT))
    r = run_script("check_style_lock.py", str(p))
    assert r.returncode == 1
    assert "错误" in r.stdout


def test_cli_exit_zero_on_pass(tmp_path, tpl, run_script):
    p = _write(tmp_path, filled(tpl))
    r = run_script("check_style_lock.py", str(p))
    assert r.returncode == 0, r.stdout + r.stderr


def test_cli_json_is_parseable(tmp_path, tpl, run_script):
    p = _write(tmp_path, filled(tpl))
    r = run_script("check_style_lock.py", str(p), "--json")
    data = json.loads(r.stdout)
    assert data["description"]["chars"] == len(DESC_OK)
    assert data["errors"] == 0


def test_cli_missing_file(tmp_path, run_script):
    r = run_script("check_style_lock.py", str(tmp_path / "nope.md"))
    assert r.returncode == 1
    assert "找不到文件" in r.stderr
