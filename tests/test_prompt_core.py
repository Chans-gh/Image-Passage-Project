"""`check_prompt.py`：序号角标有没有写清块里放什么。

这条检查来自 2026-12-08 的实测（`render-routing.md` §5.1、`prompt-recipes.md` §1.2）：
同一句「序号标签用深红色块」，模型一次自己编词（「先一」「再一」）、
一次把整句正文塞进块里（块宽参差）。

两侧都必须验：
  - 该报的：声明了角标、全文没写角标内容
  - 该过的：**真实提示词的写法**——序号值写在第 3、5 层，第 4 层只有「编号角标」

第二类是重点。判据如果只看第 4 层，会把 `image-passage-work/低情商12格清单/P01`
这种完全合规的提示词误报成缺陷，那样就会被用户当成噪音照改文案，
等于用检查器反推出错误写法。
"""
from __future__ import annotations

import json

import pytest


# ─────────────────── 夹具：两种真实写法 ───────────────────

# 缺陷写法。取自 2026-12-08 测 B 的实际提示词（家庭火锅清单 P02），
# 第 4 层声明了「色块序号标签」，第 5 层只有正文，没写角标里放什么。
BADGE_NO_CONTENT = """【3 版式】顶部 12%：页面标题；中部 68%：三批次下锅顺序，共三个横条。

【4 设计要求】结构元素：细描边横条、色块序号标签、细线分隔（至少 3 类）。

【5 文字】只出现以下文字，逐字使用：
  主标题：「下锅顺序就分三批」
  第一批：「先下耐煮的」
  第二批：「再下易熟的」
  第三批：「最后下叶菜」
"""

# 合规写法。摘自真实提示词 P01（低情商 12 格）的【3】【4】【5】三层，
# 只删掉与序号无关的版式与配色描述，序号相关部分逐字保留：
# 第 4 层只写「编号角标（实心小圆＋白色数字）」，
# 具体序号值在第 3 层「数字 1 到 12」与第 5 层「序号「1」」。
BADGE_CONTENT_ELSEWHERE = """【3 版式】…

序号与格位严格一一对应，按「从左到右、从上到下」填：
第一行 3 格：最左「1」、中间「2」、最右「3」
数字 1 到 12 每个只出现一次，不重复、不跳号。

【4 设计要求】
结构元素：分栏分格、细线图标、编号角标（实心小圆＋白色数字）、半透明浅色圆斑。

【5 文字】
条目 1：序号「1」 短标题「抢着比惨」 解释「你说累，他立刻说自己更累。」
条目 2：序号「2」 短标题「提前总结」 解释「话没说完他就接「我知道」。」
"""


# ─────────────────── 该报的一侧 ───────────────────

def test_badge_without_content_is_reported():
    """声明了序号角标却没说装什么 → 必须报。"""
    from check_prompt import check_text

    codes = [i["code"] for i in check_text(BADGE_NO_CONTENT)]
    assert "badge-no-content" in codes, "这是测 B 的实际缺陷，不能放过"


def test_reported_detail_names_the_trigger():
    """报错要说清是哪个词触发的，否则用户不知道该改哪句。"""
    from check_prompt import check_text

    issues = [i for i in check_text(BADGE_NO_CONTENT) if i["code"] == "badge-no-content"]
    assert issues, "没报"
    assert "序号标签" in issues[0]["detail"], issues[0]["detail"]
    assert "§1.2" in issues[0]["detail"], "要指到规则文档，用户才知道正确写法"


def test_multi_badge_without_content_is_still_reported():
    """多个角标但一个值都没写 → 报 no-content（不是另报一条 width）。

    测 B 第一次的错法就是这种：三个块、没有一个写清装什么。
    """
    from check_prompt import check_text

    text = "结构元素：编号角标，共三个，按先后顺序排列。"
    codes = [i["code"] for i in check_text(text)]
    assert codes == ["badge-no-content"], codes


# ─────────────────── 该过的一侧 ───────────────────

@pytest.mark.parametrize("text", [
    "结构元素：色块序号标签，块内只有数字 1、2、3。",
    "结构元素：编号角标，块内只有数字 1。",
    "结构元素：编号角标（圆内标 01／02／03）。",
    "结构元素：序号色块，只写数字，不写文字。",
    "结构元素：编号角标。\n条目 1：序号「1」 短标题「抢着比惨」。",
])
def test_badge_content_written_passes(text: str):
    """只要全文任一处说清了角标内容，就不该报 no-content。"""
    from check_prompt import check_text

    codes = [i["code"] for i in check_text(text)]
    assert "badge-no-content" not in codes, text


def test_real_prompt_passes():
    """真实提示词的写法必须过——序号值分散在第 3、5 层，不在第 4 层。"""
    from check_prompt import check_text

    codes = [i["code"] for i in check_text(BADGE_CONTENT_ELSEWHERE)]
    assert codes == [], f"真实合规写法被误判：{codes}"


@pytest.mark.parametrize("text", [
    "结构元素：细描边横条、细线分隔、色块。",
    "结构元素：浅色色块分区，分左右两栏。",
    "结构元素：编号角标。本页不出现任何序号。",
    "结构元素：色块序号标签。但本页不用序号，只有标题和两行正文。",
])
def test_no_badge_declared_passes(text: str):
    """没声明角标、或声明后明确说不用 → 不报。

    第二类是真实场景：第 4 层照风格锁列了「编号角标」这个类别，
    但这一页实际不用。此时报错等于逼用户删掉结构元素清单。
    """
    from check_prompt import check_text

    codes = [i["code"] for i in check_text(text)]
    assert codes == [], text


def test_width_is_not_checked_by_script():
    """块宽不设检查——这是主动决定，不是遗漏。

    测 B 两次失败的根因都是「块内内容没写」，块宽参差是第二种错法的**表现**；
    而「什么等宽」在文本里定位不了（真实提示词写的是「格与格等宽等高」，
    说的是格子不是角标）。判不准就不判，只留在 `prompt-recipes.md` §1.2 作建议。
    """
    from check_prompt import check_text

    assert check_text("结构元素：编号角标，数字 1 到 3 各一次，三个块宽度相同。") == []
    # 没写等宽也不报
    assert check_text("结构元素：编号角标，数字 1 到 3 各一次。") == []


# ─────────────────── 代码块提取 ───────────────────

def test_extract_takes_first_code_block():
    """prompt.md 里有说明文字时，只查 ```text 代码块，不查说明。"""
    from check_prompt import extract_prompt

    doc = "说明里写了色块序号标签。\n\n```text\n【5 文字】只有标题。\n```\n"
    got = extract_prompt(doc)
    assert "色块序号标签" not in got, "不该把代码块外的说明也算进提示词"
    assert "【5 文字】" in got


def test_extract_falls_back_to_whole_text():
    """没有代码块时读全文，与 call_image_api.py 口径一致。"""
    from check_prompt import extract_prompt

    doc = "【4 设计要求】色块序号标签。\n"
    assert extract_prompt(doc) == doc


# ─────────────────── CLI 契约 ───────────────────

def _write_prompt(root, page: str, body: str):
    d = root / page
    d.mkdir(parents=True, exist_ok=True)
    (d / "prompt.md").write_text(f"# 提示词｜{page}\n\n```text\n{body}\n```\n", encoding="utf-8")
    return d


def test_cli_dir_mode_scans_all_pages(run_script, tmp_path):
    """传目录 → 扫全部 P*/prompt.md。"""
    _write_prompt(tmp_path, "P01", BADGE_NO_CONTENT)
    _write_prompt(tmp_path, "P02", BADGE_CONTENT_ELSEWHERE)

    r = run_script("check_prompt.py", str(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "P01" in r.stdout and "P02" not in r.stdout
    assert "2 份提示词" in r.stdout


def test_cli_single_file_mode(run_script, tmp_path):
    """传单个 prompt.md → 只查那一份。"""
    d = _write_prompt(tmp_path, "P01", BADGE_NO_CONTENT)
    r = run_script("check_prompt.py", str(d / "prompt.md"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "badge-no-content" in r.stdout
    assert "1 份提示词" in r.stdout


def test_cli_strict_turns_warning_into_error(run_script, tmp_path):
    """--strict 把提醒升级为错误，退出码 1——想要拦住出图时用。"""
    _write_prompt(tmp_path, "P01", BADGE_NO_CONTENT)

    loose = run_script("check_prompt.py", str(tmp_path))
    assert loose.returncode == 0, "默认只提醒，不该拦"
    assert "默认只提醒" in loose.stdout

    strict = run_script("check_prompt.py", str(tmp_path), "--strict")
    assert strict.returncode == 1
    assert "[错误]" in strict.stdout


def test_cli_json_output(run_script, tmp_path):
    """--json 可机读，errors/warnings 分开计数。"""
    _write_prompt(tmp_path, "P01", BADGE_NO_CONTENT)

    r = run_script("check_prompt.py", str(tmp_path), "--json")
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["mode"] == "dir"
    assert data["warnings"] == 1 and data["errors"] == 0
    assert data["issues"][0]["code"] == "badge-no-content"


def test_cli_clean_prompt_exits_zero_silently(run_script, tmp_path):
    """没有问题时不出噪音。"""
    _write_prompt(tmp_path, "P01", BADGE_CONTENT_ELSEWHERE)
    r = run_script("check_prompt.py", str(tmp_path))
    assert r.returncode == 0
    assert "没有发现问题" in r.stdout
    assert "badge-" not in r.stdout


def test_cli_missing_file_errors(run_script, tmp_path):
    """路径不存在要明确报错，不能静默通过。"""
    r = run_script("check_prompt.py", str(tmp_path / "nope" / "prompt.md"))
    assert r.returncode == 1
    assert "找不到文件" in r.stderr


def test_cli_empty_dir_errors(run_script, tmp_path):
    """目录在但没有 P*/prompt.md → 报错。

    「扫到 0 份就全绿」会让流水线误以为检查过了。
    """
    r = run_script("check_prompt.py", str(tmp_path))
    assert r.returncode == 1
    assert "没有找到" in r.stderr
