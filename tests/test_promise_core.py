"""L1 承诺匹配：`real_chars` / `solid_grams` / `solid_chars` / `promise_match` / `judge_promise`。

这几个函数是「一个主承诺、五处承接」里**唯一可算的一环**：
封面（plan.md P01）写一句、文案（copy.md）写一句，靠词面重合度判断是不是同一件事。

**这是词面方法，不是语义判断**，所以判定分三档而不是一刀切：

| 档位 | 条件 | 处置 |
|---|---|---|
| `ok` | 重合 ≥ 0.5 | 通过 |
| `weak` | 0.25 ~ 0.5 | warning，提示人工确认 |
| `fail` | < 0.25 | error，拦交付 |

标定依据是 26 对样本（16 对同义改写、10 对跨赛道不同承诺），全部由真实采集内容归纳
（`test/research-baseline/*.csv`，2026-11-09~11-21 采集）。实测分布：

    同义改写        0.29 0.44 0.50 0.50 0.50 0.55 0.56 0.56 0.57 0.60 0.60 0.60 0.67 0.71 0.75 0.75
    跨赛道不同承诺  0.00 ×9，0.12

两者之间有 0.17 的空隙，**0.40~0.60 区间里 8 个全是同义改写、0 个不同承诺**。

本文件的断言分四类，不要混：

1. 该匹配的 → 断言不到 `fail`（合法路径，防止「加了检查反而过不了」）
2. 该拦的   → 断言落 `fail`
3. 已知局限 → 断言**当前**行为并注明这是记录的局限，不是期望（见 `test_shared_topic_*`）
4. 纯函数细节 → `real_chars` / `solid_grams` / `solid_chars` 的边界

第 3 类为什么存在：词面方法分不开「同一话题的两个不同切入点」。
把这类写成「应当 fail」会让测试长期红着没人看；写成「应该通过」又是在骗自己。
所以显式断言它现在只到 `weak`，并在文档里写明这一档只提示、不拦交付。
"""
from __future__ import annotations

import pytest

from check_promise import (
    PROMISE_FAIL,
    PROMISE_WEAK,
    judge_promise,
    promise_match,
    real_chars,
    solid_chars,
    solid_grams,
)

# 真实案例里的主承诺（相册重复照片，5 页）
PROMISE = "3步清掉相册里的重复照片"


# ─────────────────────────── real_chars ───────────────────────────


def test_real_chars_strips_punctuation():
    """标点、空白、全角符号都要去掉，只留中文/字母/数字。"""
    assert real_chars("3步，清掉「相册」里的！重复照片。") == "3步清掉相册里的重复照片"


def test_real_chars_keeps_alnum():
    """字母数字保留（连字符与空格属于分隔符，去掉）。"""
    assert real_chars("abc-123 def") == "abc123def"


def test_real_chars_empty():
    assert real_chars("") == ""
    assert real_chars("，。！？——") == ""


# ─────────────────────────── solid_grams ───────────────────────────


def test_solid_grams_bigrams():
    """连续二字片段，首尾相接。"""
    assert solid_grams("清理相册") == {"清理", "理相", "相册"}


def test_solid_grams_drops_all_stopword_bigrams():
    """两端都是虚字的片段不进比对集合——否则「的了」「是在」会把无关句子拉高。"""
    assert solid_grams("的了是在") == set()


def test_solid_grams_single_char_is_empty():
    """单字切不出二字片段，返回空集；调用方据此判「无法比对」而放行。"""
    assert solid_grams("的") == set()
    assert solid_grams("清") == set()


def test_solid_grams_mixed_keeps_only_solid():
    """含实字的片段保留，纯虚词的丢弃。"""
    g = solid_grams("相册里的")
    assert "相册" in g
    assert "里的" not in g


# ─────────────────────────── solid_chars ───────────────────────────


def test_solid_chars_single_characters():
    """单字粒度：不要求相邻，把实词拆到字。"""
    assert solid_chars("清理相册") == {"清", "理", "相", "册"}


def test_solid_chars_drops_stopwords():
    """虚字不进集合——「的」「里」这类会白送重合度。"""
    assert solid_chars("相册里的") == {"相", "册"}
    assert solid_chars("的了是在") == set()


def test_solid_chars_ignores_word_order():
    """词序不影响结果——这正是它比二字片段适合比较承诺的原因。

    「衣柜收纳」与「收纳衣柜」在二字片段下完全不同（衣柜/柜收/收纳 vs 收纳/纳衣/衣柜），
    在单字下是同一组字。
    """
    assert solid_chars("衣柜收纳") == solid_chars("收纳衣柜")
    assert solid_grams("衣柜收纳") != solid_grams("收纳衣柜")


def test_solid_chars_keeps_alnum():
    """字母数字保留：PPT、365、2.0 里的「20」都是承诺的一部分。"""
    assert "P" in solid_chars("PPT模板")
    assert "3" in solid_chars("3步清掉")


# ──────────────────── promise_match：该匹配的（合法路径） ────────────────────


@pytest.mark.parametrize(
    "cover,body",
    [
        (PROMISE, PROMISE),                       # 一字不差
        ("3步清掉相册中的重复照片", PROMISE),       # 里 → 中
        ("清掉相册重复照片", PROMISE),              # 封面更短
        ("3步清掉相册里的重复照片又快又安全", PROMISE),  # 封面更长
        ("3步清掉相册里的重复照片。", PROMISE),      # 只差标点
    ],
)
def test_same_promise_passes(cover: str, body: str):
    """这些是同一件事，必须不到 `fail`——否则合法文案被拦在交付门口。

    这一组是「合法路径」——v0.11.0 的教训是只验报错侧，
    结果正确填法反而过不了（`verdict-forced-conflict` 就是这么出的）。
    """
    assert judge_promise(promise_match(cover, body))[0] != "fail"


def test_identical_is_one():
    assert promise_match(PROMISE, PROMISE) == 1.0


def test_containment_is_one():
    """一方完全包含另一方时直接满分——用 min 作分母的用意就在这里。"""
    assert promise_match("清掉相册里的重复照片", PROMISE) == 1.0


def test_empty_is_one():
    """空串返回 1.0 是刻意的：无法比对时不拦。

    空承诺由 `no-promise` / `cover-fields` 在别处拦，不归这里管。
    """
    assert promise_match("", PROMISE) == 1.0
    assert promise_match(PROMISE, "") == 1.0


def test_all_stopwords_is_one():
    """纯虚词切不出片段，同「无法比对」，放行。

    边界：封面真写「的了是在」这种废话会走到这里。
    但 `title-density` 会先拦「中段没货」，所以这条路径不是无人把守。
    """
    assert promise_match("的了是在", PROMISE) == 1.0


# ──────────────────── promise_match：该拦的（缺陷捕获） ────────────────────


@pytest.mark.parametrize(
    "cover",
    [
        "一键清理手机所有垃圾",   # 清理对象不同：手机垃圾 vs 相册重复照片
        "把衣柜空间利用到极致",   # 换个赛道，与相册毫无关系
    ],
)
def test_different_promise_blocked(cover: str):
    """跨对象的不同承诺必须落 `fail`，否则 promise-mismatch 形同虚设。

    刻意只收与 `PROMISE` 几乎不共享实词的样本。共享话题词的（如「清理相册垃圾文件」）
    落 `weak` 而非 `fail`，原因见下面 `test_shared_topic_only_reaches_weak`。
    """
    assert judge_promise(promise_match(cover, PROMISE))[0] == "fail"


# ──────────────────── 真实样本集：同义改写必须不到 fail ────────────────────
#
# 26 对样本全部由真实采集内容归纳（`test/research-baseline/*.csv`，2026-11-09~11-21）。
# 归纳方式：从真实爆款帖的标题与正文里提炼出「这条笔记承诺什么」，再按真实作者的
# 措辞习惯写第二种说法（plan.md P01 偏钩子、copy.md 主承诺偏完整）。
#
# ⚠ 这批样本是**归纳**的，不是直接从页面抄的——真实帖没有「主承诺」字段。
# 归纳者是我，取舍口径是「同一个承诺、允许换词换序」，所以它们能证明方法不再误拦
# 常见的改写，但**不能**当作语义等价的权威标注。

SYNONYM_PAIRS = [
    # (plan.md P01 主承诺, copy.md 主承诺, 来源赛道)
    ("清掉手机相册里的重复照片", "3步清掉相册重复图", "相册整理"),
    ("1万份PPT模板免费拿", "10000+份大学生PPT模板无偿分享", "PPT模板"),
    ("宝宝衣柜分区收纳的思路", "宝宝衣柜收纳整理2.0", "衣柜收纳"),
    ("内衣改成挂起来收纳", "内衣只挂不叠", "衣柜收纳"),
    ("把衣柜空间利用到极致", "衣柜扩容", "衣柜收纳"),
    ("几十块搞定宝宝衣柜收纳", "低成本搭出宝宝衣柜收纳", "衣柜收纳"),
    ("相册照片去重", "手机里重复照片怎么清", "相册整理"),
    ("衣柜分层收纳的方法", "衣柜怎么分层放", "衣柜收纳"),
    ("深柜配饰收纳技巧", "衣柜深柜怎么收纳配饰", "衣柜收纳"),
    ("换季衣柜整理方案", "换季怎么整理衣柜", "衣柜收纳"),
    ("奶蛙画风自我介绍PPT", "奶蛙模板自我介绍直接改字", "PPT模板"),
    ("大学生职业规划PPT模板", "职业规划参赛PPT清新淡雅", "PPT模板"),
    ("考研365分经验分享", "华南师大计算机考研上岸经验", "考研"),
    ("考研两天注意事项", "考研前该做哪些准备", "考研"),
    ("小户型衣柜收纳盒推荐", "适合小户型的棉麻收纳盒", "衣柜收纳"),
    ("洗漱台收纳整理", "卫生间洗漱台怎么收纳", "收纳整理"),
]


@pytest.mark.parametrize(
    "a,b,scene",
    SYNONYM_PAIRS,
    ids=[f"{s}-{i}" for i, (_, _, s) in enumerate(SYNONYM_PAIRS)],
)
def test_synonym_rewording_not_fail(a: str, b: str, scene: str):
    """同一件事的两种说法，不能落到 `fail`（D-02，2026-12-07 修）。

    修复前这 16 对**全部**被误拦：二字片段法最低 0.143、最高 0.500，无一过线。
    根因是二字片段要求两个字相邻且顺序一致，而同义改写恰好把搭配打散：
    「内衣·衣收·收纳」在「内衣只挂不叠」里全部落空，可它明明就是同一件事。

    允许落到 `weak`——「考研两天注意事项」与「考研前该做哪些准备」只共享「考研」
    两个字，词面就该低。那一档给 warning 提示人工看，不拦交付。
    **误拦的代价比漏提示大**：用户会去改文案迁就检查器。
    """
    level, _ = judge_promise(promise_match(a, b))
    assert level != "fail", f"[{scene}] {a} × {b} 被误判为两件事（重合 {promise_match(a, b):.3f}）"


@pytest.mark.parametrize(
    "a,b,scene",
    SYNONYM_PAIRS,
    ids=[f"{s}-{i}" for i, (_, _, s) in enumerate(SYNONYM_PAIRS)],
)
def test_synonym_rewording_is_symmetric(a: str, b: str, scene: str):
    """两处承诺谁写在 plan、谁写在 copy，结果必须一样。

    调用侧只保证「传两个字符串」，不保证顺序。不对称的话，
    同一对文案换个填写顺序就换个结论，用户没法理解。
    """
    assert promise_match(a, b) == pytest.approx(promise_match(b, a))


# 跨赛道配错：必然不是同一件事
CROSS_SCENE_PAIRS = [
    ("清掉手机相册重复图", "衣柜空间翻倍利用"),
    ("1万份PPT模板免费拿", "宝宝衣柜分区收纳"),
    ("内衣改成挂起来收纳", "衣柜抽屉怎么分隔"),
    ("几十块搞定宝宝衣柜收纳", "1万份PPT模板免费拿"),
    ("洗漱台收纳方案", "干皮护肤流程"),
    ("衣柜分层收纳", "相册照片去重"),
    ("考研365分经验", "奶蛙自我介绍PPT"),
    ("换季衣柜整理", "考研两天注意事项"),
    ("小户型收纳盒推荐", "大学生职业规划PPT"),
    ("内衣只挂不叠", "洗漱台收纳"),
]


@pytest.mark.parametrize(
    "a,b", CROSS_SCENE_PAIRS, ids=[f"cross-{i}" for i in range(len(CROSS_SCENE_PAIRS))]
)
def test_cross_scene_promises_fail(a: str, b: str):
    """不同赛道的两件事必须落 `fail`——这是 promise-mismatch 存在的理由。

    与上面同义改写那组成对：只验「合法的不被拦」会把判定改成恒通过，
    那这个检查就真的白写了。实测这 10 对全部在 0.00~0.12，与同义区间隔得很开。
    """
    assert judge_promise(promise_match(a, b))[0] == "fail"


# ──────────────────── 已知局限：同一话题、不同切入点 ────────────────────


@pytest.mark.parametrize(
    "a,b",
    [
        ("清理相册垃圾文件", "3步清掉相册里的重复照片"),   # 对象不同：垃圾文件 vs 重复照片
        ("教你清理手机相册", "3步清掉相册里的重复照片"),   # 只说教，没给具体承诺
        ("相册照片太多怎么办", "3步清掉相册里的重复照片"), # 泛化成疑问句
    ],
)
def test_shared_topic_only_reaches_weak(a: str, b: str):
    """**记录局限，不是期望行为。**

    这三句都跟「清掉相册重复照片」共享话题词（相册、清理、照片），
    但对象或承诺强度不同，按语义应当算两件事。词面方法分不开：

    - 共享的「相册」「清理」占比大，把分数顶到 0.37~0.44；
    - 真正区分的那部分（垃圾文件 / 重复照片）只占少数，压不动总分。

    所以现在只到 `weak`（warning，不拦交付）。**要收紧这条，不能靠调阈值**——
    同义改写里最低的两对是 0.29、0.44，门槛一抬就先把合法的拦了。
    真要做，得引入「对象词必须一致」的检查，那需要句法信息，超出词面方法的范围。

    这条测试写在这里是为了：以后有人想「把 shared-topic 也拦住」时，
    先看到这段说明它为什么不是简单调参能解决的。
    """
    level, _ = judge_promise(promise_match(a, b))
    assert level == "weak", (
        f"行为变了：{a} 现在落 {level}。若是收紧了检查，请更新本用例与 KNOWN_DEFECTS 的说明"
    )


def test_threshold_has_buffer():
    """阈值附近要有缓冲带，不能是单点（D-03，2026-12-07 修）。

    原实现是单点 0.6：「清掉相册重复照片很简单」恰好 0.600，加一个字就翻转结论。
    现在改成三档（0.25 / 0.5），0.40~0.60 区间里的 8 个真实样本全是同义改写，
    措辞微调不会一步跨过整个 `weak` 带。
    """
    score = promise_match("清掉相册重复照片很简单", PROMISE)
    level, _ = judge_promise(score)
    assert level == "ok", f"这句明显是同一件事，却落 {level}（重合 {score:.3f}）"
    # 缓冲带两侧都要有：不是把阈值调低就完事
    assert PROMISE_FAIL < PROMISE_WEAK, "两档阈值写反了"
    assert PROMISE_WEAK - PROMISE_FAIL >= 0.2, "两档太近，等于又变回单点阈值"


@pytest.mark.parametrize(
    "score,expected",
    [
        (1.0, "ok"), (0.75, "ok"), (0.5, "ok"),          # == 0.5 算通过
        (0.499, "weak"), (0.3, "weak"), (0.25, "weak"),   # == 0.25 算 weak
        (0.249, "fail"), (0.1, "fail"), (0.0, "fail"),
    ],
)
def test_judge_promise_boundaries(score: float, expected: str):
    """三档的边界值逐个钉住，含「等于阈值」这一档。

    两处都写成 `>=`：0.5 与 0.25 本身归上一档。
    边界不写清的话，`>=` 改成 `>` 这种改动不会有任何测试报警。
    """
    assert judge_promise(score)[0] == expected


def test_judge_promise_returns_reason_only_when_not_ok():
    """`ok` 时不要理由——通过的东西不该再给人一句解释。"""
    assert judge_promise(0.8) == ("ok", "")
    level, why = judge_promise(0.3)
    assert level == "weak" and why
    level, why = judge_promise(0.1)
    assert level == "fail" and why
