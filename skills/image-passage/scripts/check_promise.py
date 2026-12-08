#!/usr/bin/env python3
"""承诺链检查：封面与标题是否给出并承接了同一个主承诺。

    python3 check_promise.py <项目>/copy.md
    python3 check_promise.py <项目>/copy.md --plan <项目>/plan.md --spec <项目>/pages/P01/spec.md
    python3 check_promise.py <项目>/copy.md --strict --json

规则见 references/promise-chain.md。

**强度划分（2026-12-07 定）**：只有封面与标题强制，正文只建议。

| 码 | 级别 | 拦什么 |
|---|---|---|
| no-promise | error | 有「承诺」节但主承诺为空 |
| cover-fields | error | 封面三问或承诺字段缺 |
| title-segments | error | 标题前/中/后三段不齐 |
| title-density | error | 标题中段几乎没有实词 |
| title-back-repeat | warning | 后段在复述中段（覆盖率 ≥65% 且无推进词，见 `back_is_repeat`） |
| persona-flat | error | 封面有人物，但表情或情绪基调没写，或只写了「微笑」「开心」这类词 |
| persona-conflict | warning | 既写「不出现」又填了人物字段 |
| promise-mismatch | error | 封面主承诺与 copy.md 主承诺词面几乎无重合（<25%） |
| promise-weak | warning | 词面重合偏低（25%~50%），需人工确认是不是同一件事 |
| promise-orphan | warning | 承诺关键词在正文一个都没命中 |
| body-no-bridge | warning | 正文首句没接住承诺 |
| type-missing | warning | 承诺类型未填 |
| hook-missing | warning | 标题没写 H 编号 |
| hook-mismatch | warning | 钩子不在该承诺类型的常用集合里 |
| legacy-template | warning | copy.md 没有「承诺」节（旧版模板）；--strict 时升 error |

**主承诺比对是词面方法，不是语义判断，所以分三档而不是一刀切。**
判 `promise-mismatch`（error）只在重合 <25% 时——那一档在 26 对真实样本里没出现过
合法的同义改写。25%~50% 给 warning：这个区间里「合法的同义改写」与「同一话题的
不同切入点」混在一起，词面分不开，机器不该替人下这个结论。详见 `judge_promise`。

**「填了字段」不等于「封面达标」。** 本脚本不判抓眼、不判感染力、不判「3 秒看得懂」——
那三项只能看图，见 promise-chain.md §五。但「只能人看」不等于「不用留痕」：封面 P01
必须在 qa.md 留下「第一视角」三行，由 `workspace.py gate` 校验在不在（promise-chain.md §三之二）。
检查通过只说明结构完整。

只依赖标准库。退出码：有 error 时为 1。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# 判定「标题中段有没有货」时，这些字不算实质内容
FILLER = set("的了是在和就都而及与着或一个上中下之其所以因为如果但是这那")

# 提取承诺实词时丢弃的虚字：两端都是虚字的二字片段不进比对
STOP = set("的了是在和与就都而及着或把被让给对从向往没不很更最要会能可应该你我他她它们这那上中下里个们些很")

# 首句承接的显式信号词
BRIDGE_WORDS = (
    "所以", "其实", "先说", "直接说", "结论", "答案是", "先说结论", "先说结果",
    "上次", "前面", "接着", "下面", "这篇", "今天", "起因", "因为", "先说重点",
)

# 封面人物写「不出现」的写法：出现即视为声明没有人
PERSON_NONE_MARK = "不出现"

# 承诺类型 → 该类型常用的钩子（content-templates.md §5.1）。
# 钩子是承诺的开口方式：结果只能靠「展示」或「对比」看见，方法要靠「条数」或「卡点」开口。
# 不在这张表里的钩子不是错的，但属于「侧切」，见 HOOK_SIDE。
PROMISE_HOOKS = {
    "结果": ("H01", "H06"),
    "方法": ("H05", "H02"),
    "判断": ("H08", "H06", "H13"),
    "资源": ("H09", "H05"),
    "情绪": ("H12", "H03", "H02"),
}

# 侧切钩子：钩的是入口而不是承诺本身，任何承诺类型都可以用，但要说明怎么走到主承诺。
HOOK_SIDE = frozenset({"H04", "H07", "H10", "H11", "H14", "H15"})

# 只写这些词按「没指定表情」处理（promise-chain.md §三之一「强度」）。
# 理由：这些词在生成时都会被画成同一种标准笑脸/标准表情，等于没写；
# 而「开心地大笑，眼睛眯成一条缝」这种带具体状态的要放行，所以只在整串等于这些词时判 flat。
PERSONA_FLAT_WORDS = {
    "微笑", "笑着", "笑容", "笑脸", "开心", "高兴", "快乐", "愉快", "愉悦",
    "自然", "亲切", "温和", "温柔", "友善", "淡定", "平静", "轻松", "认真", "专注",
}
PERSONA_FLAT_PREFIX = ("很", "非常", "比较", "有点", "略微", "些许", "淡淡的", "淡淡")


def persona_is_flat(value: str) -> bool:
    """整串只是「微笑」「很开心」这类词时返回 True。带具体状态描述的不算。"""
    s = re.sub(r"[\s。，、；：！？·…—\-~～\"'“”‘’()（）]", "", value)
    changed = True
    while changed and s:
        changed = False
        for prefix in PERSONA_FLAT_PREFIX:
            if s.startswith(prefix) and len(s) > len(prefix):
                s = s[len(prefix):]
                changed = True
        # 「很开心的」「认真地」这类只差一个助词的也算同一档；不剥「着」（「笑着」本身就是一个词）
        if len(s) > 1 and s[-1] in "的地得":
            s = s[:-1]
            changed = True
    return s in PERSONA_FLAT_WORDS


def read_sections(text: str) -> dict:
    out: dict = {}
    cur = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            cur = line[3:].strip()
            out[cur] = []
        elif cur:
            out[cur].append(line)
    return out


def strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<!--.*?-->", "", s, flags=re.S)).strip()


def read_kv(lines: list) -> dict:
    """读 `- 键：值` 或 `- 键: 值`，去掉 HTML 注释与引号。"""
    kv: dict = {}
    for line in lines:
        m = re.match(r"^\s*-\s*([^：:]{1,20})\s*[：:]\s*(.*)$", line)
        if not m:
            continue
        key = m.group(1).strip()
        val = strip_html(m.group(2))
        val = val.strip("「」\"'“” ")
        kv[key] = val
    return kv


def pick(kv: dict, *names: str) -> str:
    """按候选键名取值，兼容模板用词的小幅变动。"""
    for n in names:
        if n in kv and kv[n]:
            return kv[n]
    for k, v in kv.items():
        for n in names:
            if n in k and v:
                return v
    return ""


def solid_grams(s: str) -> set:
    """取二字片段并丢掉纯虚词的片段，用于中文词面呼应（无分词库时的近似）。

    **只用于「某个词有没有出现在一段长文本里」**（`promise-orphan` / `body-no-bridge`）。
    那种场合要的是精度：二字片段连续出现才算命中，单字撞车的误报太多。

    不要拿它做两处承诺的相似度——见 `solid_chars` 的说明。
    """
    chars = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", s)
    grams = set()
    for i in range(len(chars) - 1):
        g = chars[i:i + 2]
        if not all(c in STOP for c in g):
            grams.add(g)
    return grams


def solid_chars(s: str) -> set:
    """取实词单字集合，供 `promise_match` 比较两处短承诺。

    **为什么这里不能用 `solid_grams`**：二字片段要求两个字相邻且顺序一致，
    而同义改写恰恰会把词序和搭配打散。实测 16 对同一件事的两种说法，
    用二字片段有 16 对被判不一致（最低 0.143），换成单字集合后 14 对通过：

    | 一对承诺 | 二字片段 | 单字集合 |
    |---|---|---|
    | 内衣改成挂起来收纳 × 内衣只挂不叠 | 0.200 | 0.600 |
    | 相册照片去重 × 手机里重复照片怎么清 | 0.200 | 0.500 |
    | 清掉手机相册里的重复照片 × 3步清掉相册重复图 | 0.375 | 0.667 |

    「内衣·衣收·收纳」在「内衣只挂不叠」里全部落空，而它明明就是同一件事。
    单字丢掉词序信息，换来对改写的不敏感——这正是这个场景要的。

    反过来，单字集合不适合查「关键词是否出现在正文里」：正文长，单字撞车太多，
    所以那两处检查仍然用 `solid_grams`。**两种粒度服务两种判断，不要合并。**
    """
    return {c for c in re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", s) if c not in STOP}


def has_number(s: str) -> bool:
    return bool(re.search(r"\d|[一二三四五六七八九十百千两半]", s))


def back_repeat_ratio(middle: str, back: str) -> float:
    """后段的实词有多少已经被中段说过。用来抓「后段复述中段」。

    **不能用 `promise_match`**：它对「一方包含另一方」直接返回 1.0，
    而后段合法的写法恰恰是在中段基础上加一句——「三个动作」×「三个动作最关键的是第二个」
    会被算成 1.0 而误拦。这里是单向覆盖率，分母取后段。

    `back` 全无实词时返回 0.0（没什么可说可比的，不报）。
    """
    gb = solid_chars(back)
    if not gb:
        return 0.0
    return len(gb & solid_chars(middle)) / len(gb)


def back_is_repeat(middle: str, back: str) -> tuple[bool, float]:
    """后段是否在复述中段。两个条件都满足才判复述（见 `BACK_REPEAT` 的说明）。"""
    score = back_repeat_ratio(middle, back)
    if score < BACK_REPEAT:
        return False, score
    if any(mark in back for mark in BACK_PUSH_MARKS):
        return False, score
    return True, score


def promise_match(a: str, b: str) -> float:
    """两处承诺是不是同一件事，返回 0～1 的词面重合度。

    比字符串相等宽松得多：允许一方更长、允许虚词不同、**允许词序变化与近义词替换**
    （「相册里的」对「相册中的」、「清掉」对「去重」）。用 min 作分母，是为了让
    「封面写得短、文案写得全」不吃亏。二者互相包含时直接算满分。

    **这是词面重合，不是语义判断。** 它的能力边界要说清：

    - 能判「是不是在说同一件事」——不同承诺之间几乎不共享实词（实测最高 0.125）；
    - 判不了「是不是同一个承诺」——同一话题下两个不同切入点会落在 0.5 以上。
      所以 0.4 附近**不下结论**，只提示人工看一眼（分档见 `judge_promise`）。

    一个词面方法永远追不上口语。16 对真实归纳的同义改写里有 2 对只能到 0.29～0.44，
    因为「考研两天注意事项」与「考研前该做哪些准备」共享的字只有「考研」两个字。
    这类样本靠调参救不回来，只能靠分档 + 让人看。
    """
    ca, cb = real_chars(a), real_chars(b)
    if not ca or not cb:
        return 1.0
    if ca in cb or cb in ca:
        return 1.0
    ga, gb = solid_chars(a), solid_chars(b)
    if not ga or not gb:
        return 1.0
    return len(ga & gb) / min(len(ga), len(gb))


# 两处承诺的分档阈值。**单点阈值不成立**：词面重合 0.5 附近既有合法的同义改写，
# 也有「同一话题、不同切入点」，任何单点值都会在中间切成噪声。
#
# 标定依据：26 对样本（16 对同义改写、10 对跨赛道不同承诺），全部由真实采集内容归纳
# （`test/research-baseline/*.csv`，2026-11-09~11-21 采集）。实测分布：
#
#   同义改写  0.286 ～ 0.750（中位 0.571）——最低两对是「考研」赛道，词面确实差
#   不同承诺  0.000 ～ 0.125            ——与同义之间有 0.16 的空隙
#   同话题不同切入点  0.500 ～ 1.000     ——与同义区间重叠，无法用词面区分
#
# 所以 0.5 以下才敢说「不是同一件事」，0.25 以下才敢说「几乎无重合」。
# 调这两个数之前，先跑 `tests/test_promise_core.py` 的样本集，看误判落在哪一档。
PROMISE_WEAK = 0.5     # 低于此给 warning：可能是同义改写，也可能真是两件事
PROMISE_FAIL = 0.25    # 低于此给 error：词面几乎无重合，多半不是同一件事

# 标题「后段复述中段」的判定（promise-chain.md §四之一）。
#
# **不能用 `promise_match`**：它对「一方包含另一方」直接返回 1.0，
# 而后段合法的写法恰恰是「在中段基础上加一句」——「三个动作」×「三个动作最关键的是第二个」
# 会被算成 1.0 而误拦。所以改成**单向覆盖率**：后段的实词有多少已经被中段说过了。
#
# 但只看覆盖率不够：复述 0.67～1.00 与合法的换说法 0.60 只差 0.07，单靠数值分不开。
# 所以加第二个条件——**后段带推进标记就直接放行**。复述句不推进，自然不会有这些词。
#
#   复述   0.67  3步清掉重复照片 × 同义复述清掉重复照片   （无标记 → 报）
#   复述   0.70  3步清掉重复照片 × 简单三步清掉重复照片   （无标记 → 报）
#   合法   0.60  衣架只用挂的 × 内衣只挂不叠              （换说法，无标记，但覆盖率未到线）
#   合法   0.43  三个动作 × 三个动作最关键的是第二个       （有「最」→ 放行）
#   合法   0.14  3步清掉重复照片 × 但第二步才是关键        （有「但」→ 放行）
#
# 两个条件都要满足才报，所以误报率低；代价是**漏报率不低**（复述句里恰好带个「才」就放过了）。
# 这是故意的：这一层只提醒，宁可漏，不可逼用户去改文案迁就检查器。
BACK_REPEAT = 0.65

# 后段的「推进标记」：出现任意一个就认为后段在往前推，不做复述判断。
# 分三类，覆盖 §四之一 的三种合法写法：留一半（但／其实／真正／关键／才）、
# 给门槛（适合／如果／要是／以上）、给下一步（先／再／照着／今晚／立刻）。
#
# **「就」不算标记**：它太常见，「这三步就能清掉重复照片」正是典型的复述句，
# 列进来会把要抓的那一类全放过（实测过，收进去后复述检出率掉一半）。
BACK_PUSH_MARKS = (
    "但", "其实", "真正", "关键", "才", "反而", "却",
    "适合", "如果", "要是", "以上", "除非", "只有",
    "先", "再", "照着", "今晚", "现在", "立刻", "马上",
    "最后", "第", "最", "别", "千万", "注意", "秘密", "不是", "不用",
)


def judge_promise(score: float) -> tuple[str, str]:
    """把重合度翻译成处置档位，返回 (档位, 一句人话)。

    档位是 `ok` / `weak` / `fail`，调用方据此决定用 err 还是 warn。

    **为什么中间要留一档而不是二选一**：0.25～0.5 这个区间里，
    「合法的同义改写」和「同一话题的两个不同切入点」混在一起，词面区分不了。
    这一档给 warning 而不是 error，因为误拦的代价更大——用户会去改文案迁就检查器，
    而两处承诺都是 20 字以内的短句，「不是同一件事」人一眼就能看出来，
    机器不该替人下这个结论。

    `fail` 才报 error：0.25 以下在 26 对样本里没有出现过合法的同义改写，
    那一档基本可以断定是两件事。
    """
    if score >= PROMISE_WEAK:
        return "ok", ""
    if score >= PROMISE_FAIL:
        return "weak", "词面重合偏低，可能是同一件事的两种说法，也可能不是；请人工确认"
    return "fail", "词面几乎无重合，多半不是同一件事"


def real_chars(s: str) -> str:
    """去掉空白与标点，只留实字符，用于判断「中段有没有货」。"""
    return re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", s)


def check(copy_path: Path, plan_path: Path | None, spec_path: Path | None,
          strict: bool) -> dict:
    issues: list = []

    def err(code: str, field: str, detail: str) -> None:
        issues.append({"level": "error", "code": code, "field": field, "detail": detail})

    def warn(code: str, field: str, detail: str) -> None:
        issues.append({"level": "warning", "code": code, "field": field, "detail": detail})

    def info(code: str, field: str, detail: str) -> None:
        issues.append({"level": "info", "code": code, "field": field, "detail": detail})

    text = copy_path.read_text(encoding="utf-8")
    secs = read_sections(text)

    # ── 1. 主承诺 ──
    promise_sec = None
    for name, lines in secs.items():
        if "承诺" in name:
            promise_sec = lines
            break

    legacy = promise_sec is None
    promise = ""
    if legacy:
        (err if strict else warn)(
            "legacy-template", "承诺",
            "copy.md 没有「承诺」节，这是旧版模板，未做承诺链检查；"
            "新项目请用当前 templates/copy.md（规则见 promise-chain.md）")
    else:
        kv = read_kv(promise_sec)
        promise = pick(kv, "主承诺", "承诺")
        if not promise:
            err("no-promise", "承诺",
                "「承诺」节存在但主承诺为空；写一句「看完这页读者能拿到什么」，≤20 字")
        elif len(real_chars(promise)) > 20:
            warn("promise-long", "承诺",
                 f"主承诺 {len(real_chars(promise))} 字，超过 20 字；一条笔记只承诺一件事，"
                 "长了通常说明有两件事")

    # ── 2. 封面：plan.md P01 与 spec.md ──
    cover_seen = False
    if plan_path and plan_path.exists():
        cover_seen = True
        ptext = plan_path.read_text(encoding="utf-8")
        m = re.search(r"^###\s*P01.*?(?=^###\s|\Z)", ptext, re.M | re.S)
        if not m:
            err("cover-fields", "plan.md P01",
                "plan.md 里找不到「### P01」页块，封面策划无法核对")
        else:
            kv = read_kv(m.group(0).splitlines())
            pm = pick(kv, "主承诺")
            judge = pick(kv, "3 秒判据", "三秒判据", "3秒判据")
            hook = pick(kv, "钩子")
            ctype = pick(kv, "承诺类型")
            for label, val, why in (
                ("主承诺", pm, "封面说不出承诺，读者 3 秒内不知道能得到什么"),
                ("承诺类型", ctype, "类型决定强度上限（promise-chain.md §二）"),
                ("钩子", hook, "封面与标题必须用同一钩子或互补钩子"),
                ("3 秒判据", judge, "填「缩到 1/3 时主标题首 6 字仍可读」这类可核对的判据"),
            ):
                if not val:
                    err("cover-fields", f"plan.md P01 {label}", f"{label} 为空；{why}")
            # 封面这一处与 copy.md 那一处必须是同一个承诺——模板注释这么要求，但此前没有
            # 任何检查，实测把封面改成「一键清理手机所有垃圾」也能 0 error 通过（2026-12-07）。
            if pm and promise and not legacy:
                score = promise_match(pm, promise)
                level, why = judge_promise(score)
                detail = (f"封面写的是「{pm}」，文案写的是「{promise}」（词面重合 {score:.0%}）。"
                          f"{why}。一个主承诺，五处承接——封面这一处对不上，"
                          "读者点进来会觉得答非所问")
                if level == "fail":
                    err("promise-mismatch", "plan.md P01 主承诺 / copy.md 主承诺", detail)
                elif level == "weak":
                    warn("promise-weak", "plan.md P01 主承诺 / copy.md 主承诺", detail)

    if spec_path and spec_path.exists():
        cover_seen = True
        stext = spec_path.read_text(encoding="utf-8")
        ssecs = read_sections(stext)
        three = None
        for name, lines in ssecs.items():
            if "三问" in name or "封面" in name:
                three = lines
                break
        if three is None:
            err("cover-fields", "spec.md 封面三问",
                "spec.md 没有「封面三问」小节；封面要回答：给谁/得到什么/凭什么信（promise-chain.md §三）")
        else:
            kv = read_kv(three)
            for q in ("给谁", "得到什么", "凭什么信"):
                if not pick(kv, q):
                    err("cover-fields", f"spec.md 封面三问 {q}", f"「{q}」未填")

        # 人物：封面出现人物时，表情与情绪基调必填（属于封面，强制）
        # 「有没有人物」不能靠某个「出现：」字段判断——模板里没有这个键。作者的做法是
        # 删掉「- 不出现」再填五项，所以判据是「五项里有没有填过任何一个」。
        # 早先写成 pick(kv, "出现") 再去比 NO_PERSON，空串本身就在 NO_PERSON 里，
        # 结果 persona-flat 永远不触发（2026-12-07 修）。
        pkv = read_kv(ssecs.get("人物", [])) if "人物" in ssecs else {}
        raw_person = " ".join(ssecs.get("人物", [])).strip()
        declared_none = PERSON_NONE_MARK in raw_person
        person = {f: pick(pkv, f) for f in ("表情", "视线", "手势动作", "情绪基调", "与主标题的关系")}
        if any(person.values()):
            if declared_none:
                warn("persona-conflict", "spec.md 人物",
                     "同时写了「不出现」又填了人物字段；二者只能留一个")
            for f in ("表情", "情绪基调"):
                if not person[f]:
                    err("persona-flat", f"spec.md 人物 {f}",
                        f"封面出现人物但未写「{f}」；人物是第二套文案，"
                        "表情与情绪基调必须与主承诺一致（promise-chain.md §三之一）")
                elif persona_is_flat(person[f]):
                    err("persona-flat", f"spec.md 人物 {f}",
                        f"「{person[f]}」不算指定了{f}：这类词生成时会画成同一种标准表情，"
                        "等于没写。要写到能对上主承诺类型的程度，"
                        "如「眉展开、嘴角上扬、看向成果物」（promise-chain.md §三之一「强度」）")
            if not person["视线"]:
                warn("persona-flat", "spec.md 人物 视线",
                     "未写视线方向；看向镜头、看向标题、看向画面外，决定读者被拉进来还是被推开")

    if not cover_seen:
        info("cover-unchecked", "封面",
             "未提供 --plan / --spec，封面字段未检查；封面与标题是强制项，建议一并提供")

    # ── 3. 标题：前中后三段 ──
    title_sec = secs.get("标题", [])
    tkv = read_kv(title_sec)
    full = pick(tkv, "全文", "标题")
    if not full and not tkv:
        # 旧写法是把整句直接写在节里，根本没有字段行。只有「一个字段行都没有」时才回退，
        # 否则新版空模板会把「- 全文：」这一行当成标题（2026-12-07 修）。
        for line in title_sec:
            s = strip_html(line)
            if s and not s.startswith("#"):
                full = s
                break
    front = pick(tkv, "前段")
    middle = pick(tkv, "中段")
    back = pick(tkv, "后段")

    if not title_sec:
        err("title-segments", "标题", "copy.md 没有「## 标题」小节")
    elif not (front or middle or back):
        if full:
            # 有整句、没拆段：旧写法，降级为提醒（旧项目不该因为换了模板就拦交付）
            (err if strict else warn)(
                "title-segments", "标题",
                "标题只给了整句，未标注前段/中段/后段；三段各自要回答不同的事（promise-chain.md §四）")
        else:
            err("title-segments", "标题", "标题节是空的：全文与前段/中段/后段都没填")
    else:
        for label, val in (("前段", front), ("中段", middle), ("后段", back)):
            if not val:
                err("title-segments", f"标题 {label}", f"{label}未填")
        if middle:
            body_chars = real_chars(re.sub(r"[\d一二三四五六七八九十百千两半]", "", middle))
            if len(body_chars) < 2:
                err("title-density", "标题 中段",
                    f"中段「{middle}」除去数字后几乎没有实词；中段承担内容密度，"
                    "至少要有 1 个具体名词")
            elif not has_number(middle) and not re.search(r"[\u4e00-\u9fa5]{3,}", body_chars):
                warn("title-density", "标题 中段",
                     f"中段「{middle}」没有数字，也没有 3 字以上的具体名词；"
                     "数字、条件、人群三者最好有其一")
        if front and len(real_chars(front)) > 8:
            warn("title-front-long", "标题 前段",
                 f"前段 {len(real_chars(front))} 字，超过 8 字；划动阶段能读到的部分有限")
        # 后段复述中段：同义重复占字不推进（promise-chain.md §四之一）
        if middle and back:
            repeated, score = back_is_repeat(middle, back)
            if repeated:
                warn("title-back-repeat", "标题 后段",
                     f"后段「{back}」的实词有 {score:.0%} 是重复中段「{middle}」说过的，"
                     "而且没有推进词；后段要再推一步——留一半（最关键那步留给正文）、"
                     "给门槛（谁该看）、或给下一步（马上能做什么），见 promise-chain.md §四之一")

    if full and len(real_chars(full)) > 20:
        warn("title-long", "标题", f"标题 {len(real_chars(full))} 字，超过项目默认 20 字")

    # ── 3.1 钩子是否落在承诺类型的集合里（只提醒）──
    # 钩子是承诺的开口方式，选错不会写错字，但会让标题答的不是封面问的。
    # 只提醒不拦：侧切钩子（HOOK_SIDE）合法也要放行，判「够不够强」无依据（§五 不做的事）。
    if not legacy and promise_sec:
        ptype = pick(read_kv(promise_sec), "承诺类型")
        hook_raw = pick(tkv, "钩子")
        m_hook = re.search(r"H\d{2}", hook_raw)
        hook_code = m_hook.group(0) if m_hook else ""
        if not ptype:
            warn("type-missing", "承诺",
                 "「承诺类型」未填；它同时决定钩子可选范围与承诺的强度上限（promise-chain.md §二）")
        if not hook_code:
            warn("hook-missing", "标题 钩子",
                 "「钩子」没填 H 编号；写「痛点型」这类描述不算，钩子要对得上 "
                 "content-templates.md 第五节，才能判断它和承诺类型是否匹配")
        elif ptype:
            kind = next((k for k in PROMISE_HOOKS if k in ptype), "")
            if kind and hook_code not in PROMISE_HOOKS[kind] and hook_code not in HOOK_SIDE:
                warn("hook-mismatch", "标题 钩子",
                     f"承诺类型是「{kind}」，钩子 {hook_code} 不在该类型的常用集合里"
                     f"（{'、'.join(PROMISE_HOOKS[kind])}）。钩子是承诺的开口方式，"
                     "换一个匹配的，或说明这一侧进来怎么走到主承诺（content-templates.md §5.1）")

    # ── 4. 正文：承接与兑现（建议项）──
    # 正文节要先去注释再取首句：模板在「## 正文」下面自带一段说明性注释，不剥掉的话
    # 首句会取到「<!-- 开头承接封面…」并把整段判成没接住（2026-12-07 实跑发现）。
    body = re.sub(r"<!--.*?-->", "", "\n".join(secs.get("正文", [])), flags=re.S).strip()
    if promise and body:
        grams = solid_grams(promise)
        hit = {g for g in grams if g in body}
        if not hit:
            warn("promise-orphan", "正文",
                 f"主承诺「{promise}」的关键词在正文里一个都没出现；"
                 "不要求逐字重复，但至少要有一处呼应，否则读者会觉得答非所问")
        else:
            first = ""
            for line in body.splitlines():
                s = line.strip()
                if s and not s.startswith("#"):
                    first = s
                    break
            bridged = bool(hit & solid_grams(first)) or any(w in first for w in BRIDGE_WORDS)
            if not bridged:
                warn("body-no-bridge", "正文 首句",
                     f"首句「{first[:30]}」与承诺没有词面关系，也没有承接词；"
                     "开头要把封面的话接住（复述承诺、抛反例、直接给结果三选一）")
    elif promise and not body:
        warn("body-no-bridge", "正文", "正文为空，无法检查承接与兑现")

    return {
        "file": str(copy_path),
        "promise": promise,
        "legacy": legacy,
        "issues": issues,
        "errors": sum(1 for i in issues if i["level"] == "error"),
        "warnings": sum(1 for i in issues if i["level"] == "warning"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="承诺链检查（封面与标题强制，正文建议）")
    ap.add_argument("copy", type=Path, help="<项目>/copy.md")
    ap.add_argument("--plan", type=Path, help="<项目>/plan.md，取 P01 封面块")
    ap.add_argument("--spec", type=Path, help="<项目>/pages/P01/spec.md，取封面三问与人物")
    ap.add_argument("--strict", action="store_true",
                    help="把旧版模板与只写整句标题升为 error")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    if not args.copy.exists():
        print(f"找不到文件：{args.copy}", file=sys.stderr)
        return 2

    r = check(args.copy, args.plan, args.spec, args.strict)

    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(f"文件：{r['file']}")
        print(f"  主承诺：{r['promise'] or '（未填）'}"
              f"{'　旧版模板' if r['legacy'] else ''}")
        if not r["issues"]:
            print("  没有发现问题。")
        for i in r["issues"]:
            tag = {"error": "错误", "warning": "提醒", "info": "说明"}[i["level"]]
            print(f"  [{tag}] {i['field']}：{i['detail']}")
        print(f"  错误 {r['errors']}，提醒 {r['warnings']}")
        if r["errors"] == 0 and r["warnings"] == 0:
            print("  注：结构完整不等于封面达标；抓眼、感染力、3 秒可读仍需看图确认，"
                  "并在 pages/P01/qa.md 留下「第一视角」三行（workspace.py gate 会校验）。")

    return 1 if r["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
