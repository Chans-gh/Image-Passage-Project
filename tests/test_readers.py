"""L1/L2 文档读取器：6 份重复实现的 `read_sections` / `read_kv`。

`read_sections` / `read_kv` 在 6 个脚本里各有一份副本（`build_brief`、
`check_note_analysis`、`check_note_brief`、`check_note_record`、
`check_wechat_ref`、`check_promise`）。它们读的是同一批 Markdown，
但**并非完全相同**：

- 键名字符集不同（有的只认 ASCII 键，有的认中文键）
- 冒号全/半角支持不同
- **剥不剥行尾 HTML 注释不同**

测这一层的意义不在「一份对不对」，而在**六份是否一致**。
某一处少剥一次注释，症状是「字段值里莫名多出一段说明文字」，
然后下游比对失败、报出与真实原因无关的错误码。

差异分两类：
1. **有意差异**（键名风格、全角冒号）→ 写成参数化，逐份声明预期
2. **无意差异**（漏剥注释）→ xfail，因为规则要求剥、而它没剥
"""
from __future__ import annotations

import pytest

import build_brief
import check_note_analysis
import check_note_brief
import check_note_record
import check_promise
import check_wechat_ref

# (模块, 是否认中文键名)
READERS = [
    (build_brief, False),
    (check_note_analysis, True),
    (check_note_brief, True),
    (check_note_record, False),
    (check_promise, True),
]

# 唯一漏剥注释的那一份，单独处理
WECHAT_REF = check_wechat_ref


# ─────────────────────── read_sections 一致行为 ───────────────────────


@pytest.mark.parametrize("mod", [m for m, _ in READERS], ids=[m.__name__.replace("check_", "") for m, _ in READERS])
def test_read_sections_splits_on_h2(mod):
    """`## 标题` 切块，块内保持原顺序。六份都该如此。

    标题刻意不带「一、」序号——序号剥离是 note_brief 的额外特性，
    由下一个用例单独验，混在一起会让「切块」这个共同行为测不清。
    """
    text = "## 来源\n- url: x\n\n## 互动\n- likes: 1\n"
    secs = mod.read_sections(text)
    assert "来源" in secs
    assert any("url: x" in line for line in secs["来源"])


def test_read_sections_brief_strips_numbering():
    """`check_note_brief` 会额外剥掉「一、」「1.」这类序号前缀——它读的规格文档带编号。

    这是**有意差异**：brief 模板的节标题带中文序号，其他文档不带。
    """
    secs = check_note_brief.read_sections("## 一、页面分配\n- P01: 封面\n")
    assert "页面分配" in secs


def test_read_sections_keeps_h3_inside_section():
    """三级标题不切块，属于父节内容。"""
    text = "## 正文\n### 小标题\n内容\n"
    secs = check_promise.read_sections(text)
    assert any("小标题" in line for line in secs["正文"])


# ─────────────────────── read_kv：剥注释（5 份应为真） ───────────────────────


@pytest.mark.parametrize("mod,_", READERS, ids=[m.__name__.replace("check_", "") for m, _ in READERS])
def test_read_kv_strips_inline_html_comment(mod, _):
    """行尾的 `<!-- 说明 -->` 要去掉。

    模板里普遍用 HTML 注释写填写说明，不剥就会混进字段值。
    这是六份里最该统一的一条——它直接影响比对结果。
    """
    kv = mod.read_kv(["- url: https://example.com/a <!-- 来源链接 -->"])
    assert kv["url"] == "https://example.com/a"


def test_wechat_ref_read_kv_strips_comment():
    """微信参照的读取器也剥注释——与其余 5 份对齐（2026-12-07 修 D-04）。"""
    kv = WECHAT_REF.read_kv(["- url: https://example.com/a <!-- 来源链接 -->"])
    assert kv["url"] == "https://example.com/a"


def test_wechat_ref_read_kv_keeps_url_fragment():
    """URL 里的 `#` 不能被当成注释切掉。

    剥注释用的是 `<!--...-->` 整段匹配，不是「从 # 开始截断」，
    所以 `https://x.com/a#frag` 要原样保留——这两件事很容易被写混。
    """
    kv = WECHAT_REF.read_kv(["- url: https://example.com/a#frag"])
    assert kv["url"] == "https://example.com/a#frag"


# ─────────────────────── read_kv：键名字符集差异（有意） ───────────────────────


@pytest.mark.parametrize(
    "mod,accepts_chinese",
    READERS,
    ids=[m.__name__.replace("check_", "") for m, _ in READERS],
)
def test_read_kv_key_charset_matches_document(mod, accepts_chinese):
    """各读取器只认自己那类文档实际用到的键名风格。

    - wechat-ref / note-record 用 ASCII 键（`url:`、`likes:`）
    - note-analysis / note-brief 用中文键（`页数:`、`角色:`）
    - promise 用中文键 + 全角冒号（`「主承诺：」`）

    这条**不是缺陷**，是设计。写成参数化是为了把「谁是哪种」固定下来，
    将来有人给某个文档加了中文键却忘了改正则，这里会红。
    """
    kv = mod.read_kv(["- 页数: 5"])
    assert ("页数" in kv) is accepts_chinese


def test_read_kv_empty_value_preserved():
    """`- url:` 要得到 `""`，不能因为没值就丢掉这个键。

    丢键会让下游分不清「字段没写」与「字段写了但空」，两者处理不同。
    """
    for mod, _ in READERS:
        assert mod.read_kv(["- url:"]) == {"url": ""}


def test_read_kv_promise_accepts_fullwidth_colon():
    """承诺链读的是中文文档，全角冒号必须认。六份里只有它认。"""
    assert check_promise.read_kv(["- 页数：5"])["页数"] == "5"


@pytest.mark.parametrize(
    "mod",
    [build_brief, check_note_analysis, check_note_brief, check_note_record, check_wechat_ref],
    ids=["build_brief", "note_analysis", "note_brief", "note_record", "wechat_ref"],
)
def test_read_kv_halfwidth_colon_only_for_non_promise(mod):
    """除 promise 外，其余五份只认半角冒号——它们读的文档模板也只用半角。"""
    assert mod.read_kv(["- 页数：5"]) == {}
