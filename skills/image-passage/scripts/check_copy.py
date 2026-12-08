#!/usr/bin/env python3
"""发布文案与规格单「上图文字」检查：字数口径、平台上限、标签数、违规用语。

    python3 check_copy.py <项目>/copy.md [--platform xiaohongshu] [--tier S3]
        [--title-max 20] [--comment-max 150] [--no-comment] [--commercial] [--domain D10] [--profile image-passage-work/profile.md]
    python3 check_copy.py <项目>/copy.md --spec-dir <项目>/pages
    python3 check_copy.py --spec-dir <项目>/pages                 # 只查图上文字，不查 copy.md
    python3 check_copy.py --plan <项目>/plan.md                   # 第 ⑥ 阶段：从 plan.md 查图上文字
    python3 check_copy.py <项目>/copy.md --plan <项目>/plan.md --spec-dir <项目>/pages
    python3 check_copy.py --count "任意一段文字"

图上文字有两个来源，可任选或同时给：
  --plan <项目>/plan.md    读「## 逐页策划」里每个 ### PNN 页块的「上图文字：」条目；
  --spec-dir <项目>/pages  读每个 P*/spec.md 的「## 上图文字」小节。
同一页码在两个来源里都出现时分别报告、不合并——两者的差异本身就是「提取有没有出错」的信号。

检查项对两种来源完全一致：空文字、占位词、绝对化／功效／收益／诱导用语和账号禁用词。
提取到的逐条文字写进报告的 spec.sources[].pages，供人工照着逐字核对。
图上文字只统计字数、不与任何上限比较——本技能不设图上文字字数上限，字数仅供人工判断。
错别字与繁简混用无法用词表可靠检出，仍需看图或人工逐字核对。

字数口径（references/copywriting.md）：可见字符粗计，汉字、字母、数字、标点、表情各计 1，
不计空格和换行；标签、链接、交付说明另计。这是内部一致性口径，不代表平台的计数方式。
copy.md 的格式见 templates/copy.md（按「## 标题」「## 正文」「## 标签」等小节读取）；
spec.md、plan.md 的格式见 templates/spec.md、templates/plan.md。
只依赖标准库。退出码：有 error 时为 1。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ASSETS_DIR, load_json  # noqa: E402

TIERS = {"S0": (0, 50), "S1": (50, 150), "S2": (150, 300), "S3": (300, 500), "S4": (500, 800)}
# 支持正则：「第一」排除「第一步、第一次」等序数用法
ABSOLUTE = ["最好", "最强", "最佳", "最优", "最便宜", "最有效", "最安全", "最低价",
            # 「第一」后面跟序号量词时是结构序数，不是「第一品牌」这种绝对化断言。
            # 「层」是实测补进去的：收纳内容写「第一层／第二层」必被误报。
            r"第一(?![步次天页张周月年遍眼口轮期章节条点组印阶反时个件课季集篇层排行格区段届批部类种项位名道圈])",
            "唯一", "顶级", "极致",
            "100%", "百分百", "绝对", "万能", "永久", "零风险", "国家级", "世界级", "史上", "全网最"]
EFFICACY = ["治疗", "根治", "治愈", "药到病除", "立竿见影", "包治", "疗效", "消炎", "祛斑", "减肥神器", "七天瘦"]
FINANCE = ["稳赚", "保本", "必涨", "躺赚", "翻倍", "收益保证", "无风险收益"]
INDUCE = ["点赞过", "赞过百", "评论扣", "扣1", "扣 1", "关注后私信", "私信领取", "私信领", "求关注", "转发给",
          "一键三连", "评论区领取", "关注我领", "互粉", "互赞", "加微信", "加我微信", "加V", "加v", "+V", "+v"]
FIRST_PERSON = ["亲测", "我试过", "我用了", "我坚持", "我靠", "实测", "用了一个月", "真实体验"]
DISCLAIMER = ["不构成", "仅供参考", "请咨询", "以医生", "以专业", "以兽医", "个体差异"]
SENSITIVE_DOMAINS = {"D10", "D14", "D15", "D16", "D17", "D20", "D07"}

SPEC_SECTION = "上图文字"


def extract_quotes(line: str) -> list[str]:
    """取出一行里所有「」包住的文字，支持一层嵌套。

    **不能用 `re.findall(r"「(.*?)」")`**：非贪婪正则在遇到嵌套引号时会在第一个
    `」` 处截断。实测 `「职业生涯第六座「三大赛」冠军」` 被取成
    `职业生涯第六座「三大赛`，丢了 `」冠军` 三个字——字数少算，画面上会真少这三个字。

    改为按配对深度切分：进入第一层「开始收集，遇到更深层的「」当普通字符留着，
    回到深度 0 才收一条。这样内层的「三大赛」原样留在文字里，因为它在图上就是要
    显示成引号的。
    """
    out: list[str] = []
    depth = 0
    buf: list[str] = []
    on = False
    for ch in line:
        if ch == "「":
            depth += 1
            if depth == 1:
                buf, on = [], True
                continue
        elif ch == "」":
            if depth:
                depth -= 1
            if depth == 0 and on:
                out.append("".join(buf))
                on = False
                continue
        if on:
            buf.append(ch)
    if on and buf:
        # 写了「但没闭合。不能丢：丢进 unmarked 会报「这一行没标「」」，
        # 而用户明明标了，提示自相矛盾；收进来还至少能查合规词与字数。
        out.append("".join(buf))
    return out
# 占位词：对应 page-generation.md 第五节的硬规则——「待补素材」不能作为最终页面里的占位内容
SPEC_PLACEHOLDERS = ["待补", "待定", "待填", "TODO", "TBD", "占位", "稍后补", "XXXX", "×××"]
# 纯图页的显式声明：整节的文字就是这一句时，本页视为没有图上文字，不报空文字。
# 只收规则里定义过的写法（page-generation.md 第五节、workflow.md 第五节）。
# 不要收裸「无」这类近义词——任何一行撞上就会让整页的合规检查被静默跳过。
NO_TEXT_MARKERS = {"无文字", "无图上文字"}


def count_chars(text: str) -> int:
    n = 0
    zwj = 0
    for ch in text:
        if ch.isspace():
            continue
        cp = ord(ch)
        if ch == "‍":
            zwj += 1
            continue
        if cp in (0xFE0E, 0xFE0F) or 0x1F3FB <= cp <= 0x1F3FF or unicodedata.combining(ch):
            continue
        n += 1
    return max(0, n - zwj)


def strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def field_value(text: str, names: tuple) -> "str | None":
    """从「- 键：值」字段行取值。

    返回 **None** 表示没有这个字段行（旧版整句写法），返回 **""** 表示字段行在但没填。
    两者必须分开：前者该退回去读首行，后者不能——否则空模板会把「- 全文：」的字段名
    当成标题去数字数（实测会得到 4 字）。

    copy.md 的「标题」从 0.11.0 起拆成前段/中段/后段若干字段，但仍要能读旧文件的
    整句写法——所以两种格式并存：先找字段行，找不到再退回首行。
    """
    for line in text.splitlines():
        m = re.match(r"^\s*-\s*([^：:]{1,12})\s*[：:]\s*(.*)$", line)
        if m and m.group(1).strip() in names:
            return m.group(2).strip().strip("「」\"'“” ")
    return None


def first_line(text: str) -> str:
    """首个非空行。字段行之外还允许注释被剥掉后留下的空行。"""
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def sections(md: str) -> dict[str, str]:
    out: dict[str, str] = {}
    current = None
    buf: list[str] = []
    for line in md.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            if current:
                out[current] = "\n".join(buf).strip()
            current, buf = m.group(1), []
        elif current:
            buf.append(line)
    if current:
        out[current] = "\n".join(buf).strip()
    return out


def find(text: str, words: list[str]) -> list[str]:
    hits = set()
    for word in words:
        m = re.search(word, text) if any(c in word for c in "(?[") else (word if word in text else None)
        if m:
            hits.add(m.group(0) if hasattr(m, "group") else word)
    return sorted(hits)


def profile_banned(path: Path | None) -> list[str]:
    if not path or not path.is_file():
        return []
    m = re.search(r"禁用词[：:]\s*(.+)", path.read_text(encoding="utf-8"))
    if not m:
        return []
    return [w.strip() for w in re.split(r"[、,，/\s]+", m.group(1)) if w.strip() and "(" not in w and "（" not in w]


def level_of(line: str) -> str:
    """取一行「- 主标题：「文字」」里的层级名。没有可用的层级名时返回占位提示。

    未用「」标注的行也要能取到层级名：`- 底部小字：内容` 该得「底部小字」。
    早期这里只按「」切，没「」时整行都成了层级名，提示就写成
    「的「底部小字：内容」未用「」标注」——层级和原文重复一遍，读起来莫名其妙。
    """
    if "「" in line:
        head = line.split("「", 1)[0]
    else:
        head = re.split(r"[：:]", line, maxsplit=1)[0]
    head = head.strip().lstrip("-*·—").strip().rstrip("：:").strip()
    return head or "（未标层级）"


def declares_no_text(rows: list[str]) -> bool:
    """整页声明「本页没有图上文字」。

    只有整节内容就是这一句时才算数：任何一行带「」，或标记句之外还有别的内容，
    都按「本页有文字」处理。只看单行会把同页其他行的空文字、占位词和合规词一起
    静默跳过——那等于放过违规内容。
    """
    values: list[str] = []
    for row in rows:
        if "「" in row:
            return False
        value = re.sub(r"^[-*·—]\s*", "", row.strip())
        if "：" in value or ":" in value:
            value = re.split(r"[：:]", value)[-1]
        value = value.strip()
        if value:
            values.append(value)
    return len(values) == 1 and values[0] in NO_TEXT_MARKERS


def spec_page_lines(path: Path) -> tuple[list[dict], list[dict], bool] | None:
    """读一页 spec.md 的「## 上图文字」小节。

    返回 (逐条清单, 未标注行, 是否声明无文字)；没有该小节时返回 None。
    逐条形如 {"level": "主标题", "text": "黄叶先别急着浇水", "count": 7}；
    未用「」标注的行形如 {"level": ..., "raw": ...}，无法检查，只作提示。
    纯图页在「上图文字」小节写「- 无文字」，此时不报空文字。
    """
    sec = sections(strip_comments(path.read_text(encoding="utf-8")))
    if SPEC_SECTION not in sec:
        return None
    rows = [line.strip() for line in sec[SPEC_SECTION].splitlines() if line.strip()]
    no_text = declares_no_text(rows)
    marked: list[dict] = []
    unmarked: list[dict] = []
    for line in rows:
        if declares_no_text([line]):
            continue
        level = level_of(line)
        quotes = extract_quotes(line)
        if not quotes:
            unmarked.append({"level": level, "raw": re.sub(r"^[-*·—]\s*", "", line)})
            continue
        for text in quotes:
            marked.append({"level": level, "text": text, "count": count_chars(text)})
    return marked, unmarked, no_text


def plan_text_area(body: str) -> tuple[list[str], bool]:
    """在一个 ### 页块里找「- 上图文字：」，返回 (文字区各行, 是否找到该条目)。

    文字区 = 该条目同一行的内容，加上它下面所有缩进更深的行，直到下一个同级或更浅缩进的条目。
    """
    lines = body.splitlines()
    start = None
    inline = ""
    indent = 0
    for idx, line in enumerate(lines):
        m = re.match(r"^(\s*)-\s*上图文字[：:]\s*(.*)$", line)
        if m:
            start, indent, inline = idx, len(m.group(1)), m.group(2).strip()
            break
    if start is None:
        return [], False
    area: list[str] = []
    if inline:
        # 同一行直接跟内容时，层级名按「上图文字」记
        area.append("- " + SPEC_SECTION + "：" + inline)
    for line in lines[start + 1:]:
        if not line.strip():
            continue
        if len(line) - len(line.lstrip()) <= indent:
            break
        area.append(line.strip())
    return area, True


def plan_pages(path: Path, add) -> list[dict]:
    """按 ### PNN 切分 plan.md「## 逐页策划」，取每页「上图文字」条目。"""
    pages: list[dict] = []
    text = strip_comments(path.read_text(encoding="utf-8"))
    parts = re.split(r"(?m)^###\s+(P\d{2})[^\n]*$", text)
    for i in range(1, len(parts), 2):
        page = parts[i]
        body = parts[i + 1] if i + 1 < len(parts) else ""
        area, found = plan_text_area(body)
        no_text = declares_no_text(area)
        lines: list[dict] = []
        unmarked: list[dict] = []
        for raw in area:
            if declares_no_text([raw]):
                continue
            level = level_of(raw)
            quotes = extract_quotes(raw)
            if not quotes:
                unmarked.append({"level": level, "raw": re.sub(r"^[-*·—]\s*", "", raw)})
                continue
            for item in quotes:
                lines.append({"level": level, "text": item, "count": count_chars(item)})
        if not found:
            add("warning", "plan", f"plan.md {page} 没有上图文字小节")
        elif not lines and not unmarked and not no_text:
            # 判空必须连 unmarked 一起看。只判 lines 会与 text-unmarked 自相矛盾：
            # 同一页既报「上图文字是空的」，又说「有一行没标「」」，用户不知道该信哪条。
            add("error", "plan-empty", f"plan.md {page} 的上图文字是空的")
        pages.append({"page": page, "lines": lines, "unmarked": unmarked,
                      "found": found, "no_text": no_text})
    return pages


def spec_dir_pages(spec_dir: Path, add) -> list[dict]:
    """扫描 <项目>/pages 下每个 P*/spec.md 的「## 上图文字」小节。"""
    pages: list[dict] = []
    paths = sorted(spec_dir.glob("P*/spec.md"))
    if not paths:
        add("warning", "spec", f"{spec_dir} 下没有找到 pages/P*/spec.md，未检查图上文字")
    for path in paths:
        page = path.parent.name
        parsed = spec_page_lines(path)
        if parsed is None:
            add("warning", "spec", f"spec.md {page} 缺少「{SPEC_SECTION}」小节，无法检查图上文字")
            pages.append({"page": page, "lines": [], "unmarked": [], "found": False, "no_text": False})
            continue
        marked, unmarked, no_text = parsed
        pages.append({"page": page, "lines": marked, "unmarked": unmarked,
                      "found": True, "no_text": no_text})
    return pages


def norm_flow(items: list[str]) -> str:
    """把若干条目拼成「只留字」的字符流，用于忽略排版差异后的比对。

    两个来源的排版习惯常常不同：`plan.md` 一行里用 `／` 隔开多条，`spec.md`
    一条一行；一句话可能在某一边被断成两行；`01 丁俊晖` 可能被拆成 `01` + `丁俊晖`。
    这些都不改变「页面上最终出现哪些字」，但逐条比较会全部判成不一致。

    去掉空白、标点、箭头等一切非文字字符后拼接，断行与拆分就自然抹平了。
    """
    return re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", "", "".join(items))


# 两个来源之间「允许 spec 单方面多出」的内容：来源条与页码。
# 它们本来就该在规格单里落地（图上有这一行），而 plan.md 的「上图文字」常常只在
# 「来源条 / 示例标记」另一个字段里提过，不算漏抄。
SUPPLEMENT_RE = re.compile(r"来源|引自|转引|转自|数据来源|原始出处")
PAGENUM_RE = re.compile(r"^\s*\d+\s*/\s*\d+\s*$|^\s*off\s*$", re.I)


def is_supplementary(text: str) -> bool:
    """spec.md 单方面多出的条目是否属于「合法补充」而非「擅自加字」。"""
    t = text.strip()
    return bool(PAGENUM_RE.match(t) or SUPPLEMENT_RE.search(t))


def _covered(item: str, flow: str) -> bool:
    """该条目（去掉排版字符后）是否出现在另一侧的字符流里。

    逐条查而不是逐条相等，是为了放过「断行」与「拆分」：`今天一开始` 与
    `状态太糟糕了` 都能在 plan 的 `今天一开始状态太糟糕了` 里找到。
    """
    key = norm_flow([item])
    return not key or key in flow


def locate_hits(hits: list[str], located: list[tuple[str, dict]]) -> str:
    """把命中的词定位到「来源 页码 的「层级」：「整句」」。"""
    parts = []
    for hit in hits:
        where = [f"{label}：「{item['text']}」" for label, item in located if hit in item["text"]]
        parts.append(hit + ("（" + "、".join(where) + "）" if where else ""))
    return "、".join(parts)


def check_pages(kind: str, path: Path, pages: list[dict], add, commercial: bool, profile: Path | None) -> dict:
    """对一份来源的全部页做同一套图上文字检查，返回报告片段。

    空文字、占位词、合规词、字数清单四种检查对 plan.md 和 spec.md 完全一致，
    所以这几种 issue 的类型用来源中立的 text-* 前缀；来源由 detail 里的文件名区分。

    **未用「」标注的行同样要查合规词**。它只影响两件事：算不出字数（分不清哪部分是
    图上文字、哪部分是排版说明），以及无法参与两来源逐字比对。但「这一行里有没有
    违规词」不需要「」就能查——早先把 unmarked 整行跳过，等于给了一条绕过通道：
    实测 `- 底部小字：这是全网最好的收纳方法` 只报一句 info「无法检查」，
    「最好」这个绝对化用语一个字都没拦住。**能查的必须照查，查不了的才说查不了。**
    """
    prefix = "plan.md" if kind == "plan" else "spec.md"
    located: list[tuple[str, dict]] = []
    for pg in pages:
        head = f"{prefix} {pg['page']}"
        if pg.get("no_text"):
            add("info", "text-none", f"{head} 声明本页无图上文字")
            continue
        for item in pg["unmarked"]:
            add("warning", "text-unmarked",
                f"{head} 的「{item['level']}」有一行没标「」：「{item['raw']}」。"
                "这一行不计入字数，也不参与两个来源的逐字比对；"
                "若它确实是图上文字，给文字补上「」；若只是排版说明，从「上图文字」小节移走")
            # 原文进 located：合规词检查（下面的 joined）据此覆盖到它，命中时
            # locate_hits 能指出是「未标注的哪一行」，而不是笼统说正文里有违规词。
            located.append((f"{head} 的「{item['level']}」（未标注）", {"text": item["raw"]}))
        for item in pg["lines"]:
            where = f"{head} 的「{item['level']}」"
            located.append((where, item))
            if not item["text"].strip():
                add("error", "text-empty", f"{where}是空的（模板初始状态或尚未填写）")
            hits = find(item["text"], SPEC_PLACEHOLDERS)
            if hits:
                add("error", "text-placeholder", f"{where}含占位词：" + "、".join(hits))
        if pg["lines"]:
            total = sum(item["count"] for item in pg["lines"])
            add("info", "text-count", f"{head} 上图文字共 {total} 字")

    joined = "\n".join(item["text"] for _, item in located)
    hits = find(joined, ABSOLUTE)
    if hits:
        add("error" if commercial else "warning", "text-absolute",
            "图上文字绝对化用语：" + locate_hits(hits, located))
    for words, issue_kind, label in [(EFFICACY, "text-efficacy", "功效宣称"),
                                     (FINANCE, "text-finance", "收益承诺"),
                                     (INDUCE, "text-induce", "诱导互动")]:
        hits = find(joined, words)
        if hits:
            add("error", issue_kind, "图上文字" + label + "：" + locate_hits(hits, located))
    hits = find(joined, profile_banned(profile))
    if hits:
        add("error", "text-banned", "图上文字账号禁用词：" + locate_hits(hits, located))

    return {"kind": kind, "path": str(path),
            "pages": [{"page": pg["page"], "lines": pg["lines"],
                       "unmarked": pg["unmarked"], "no_text": pg["no_text"]} for pg in pages]}


def compare_sources(plan_src: dict, spec_src: dict, add) -> None:
    """同一页码在两个来源里的图上文字必须一致。

    spec.md 是从 plan.md 提取出来的，对不上就说明提取出错。只比文字本身，
    不比层级名——两边的层级命名本来就不一样（plan.md 写「副标题」，模板的
    spec.md 可能写「正文」）。

    **不能逐条相等就报 error。** 两个文件的排版习惯天然不同，实测一份 7 页的
    真实项目报了 6 个 error，逐页核对下来只有 2 页是真差异，另外 4 页分别是：
    规格单补了「来源：…」和「2 / 7」、一句话被断成两行、`01 丁俊晖` 被拆成
    `01` + `丁俊晖`。**这类误拦比漏提示更糟**——用户会被逼着改本来正确的内容。

    所以分三档判，只有第三档拦交付：

    | 判据 | 结论 | 级别 |
    |---|---|---|
    | 逐条相等 | 一致 | 不报 |
    | 去掉排版字符后字符流相等，或 spec 多出的都是来源条／页码 | 只是排版或合法补充 | `info` |
    | 另有实质差异 | 提取出错 | `error`，**点名是哪几条** |
    """
    plan_map = {pg["page"]: pg for pg in plan_src["pages"]}
    spec_map = {pg["page"]: pg for pg in spec_src["pages"]}
    for page in sorted(set(plan_map) & set(spec_map)):
        a = [item["text"] for item in plan_map[page]["lines"]]
        b_all = [item["text"] for item in spec_map[page]["lines"]]
        if a == b_all:
            continue

        # spec 单方面多出的来源条与页码是合法补充，先摘出去再比
        b = [t for t in b_all if not is_supplementary(t)]
        extra = [t for t in b_all if is_supplementary(t)]
        if a == b:
            add("info", "text-supplement",
                f"{page} 的 spec.md 比 plan.md 多出 "
                f"{len(extra)} 条来源／页码记录（正常，图上本来就该有这一行）："
                + "、".join(f"「{t}」" for t in extra))
            continue

        plan_flow, spec_flow = norm_flow(a), norm_flow(b)
        if plan_flow == spec_flow:
            add("info", "text-layout",
                f"{page} 的两处文字内容一致，只是排版不同"
                f"（plan.md {len(a)} 条 / spec.md {len(b)} 条，一侧断行或拆分了）")
            continue

        # 走到这里说明真有内容差。点名是哪几条，不要平铺整页让人自己逐字比。
        plan_only = [t for t in a if not _covered(t, spec_flow)]
        spec_only = [t for t in b if not _covered(t, plan_flow)]
        if not plan_only and not spec_only:
            # 两边都「互相包含」却整体不等：只可能是顺序或重复数不同，
            # 画面上的字是同一批，仍归到排版差异，不拦交付。
            add("info", "text-layout",
                f"{page} 的两处文字相同但顺序或重复次数不同，请顺手确认一眼")
            continue

        lines = [f"{page} 的图上文字在 plan.md 与 spec.md 里对不上。"]
        if spec_only:
            lines.append("spec.md 多出 plan.md 没有的内容："
                         + "、".join(f"「{t}」" for t in spec_only)
                         + "。要么 plan.md 的「上图文字」漏写了，要么规格单自己加了字")
        if plan_only:
            lines.append("spec.md 漏抄了 plan.md 里的内容："
                         + "、".join(f"「{t}」" for t in plan_only)
                         + "。规格单必须逐字忠实于策划")
        if extra:
            lines.append("（另有 " + str(len(extra)) + " 条来源／页码，属正常补充）")
        add("error", "text-mismatch", "".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description="发布文案与图上文字检查")
    parser.add_argument("copy", nargs="?", type=Path)
    parser.add_argument("--spec-dir", type=Path, help="项目 pages/ 目录；检查其中每个 P*/spec.md 的「上图文字」小节")
    parser.add_argument("--plan", type=Path, help="项目 plan.md；检查「逐页策划」里每页的「上图文字」")
    parser.add_argument("--count", help="只统计一段文字的字数")
    parser.add_argument("--platform", choices=["xiaohongshu", "wechat-tietu"])
    parser.add_argument("--tier", choices=list(TIERS))
    parser.add_argument("--title-max", type=int, default=20)
    parser.add_argument("--cover-max", type=int, default=14)
    parser.add_argument("--comment-max", type=int, default=150, help="首条评论的项目默认上限")
    parser.add_argument("--no-comment", action="store_true", help="本次不交付首条评论")
    parser.add_argument("--tags-min", type=int, default=3)
    parser.add_argument("--tags-max", type=int, default=6)
    parser.add_argument("--commercial", action="store_true", help="商业合作或推荐内容：绝对化用语记为错误")
    parser.add_argument("--domain", help="主题领域编号，如 D10；敏感领域检查提示语")
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()

    if args.count is not None:
        print(count_chars(args.count))
        return
    if args.copy is not None and not args.copy.is_file():
        parser.error(f"copy.md 路径不存在：{args.copy}")
    if args.plan is not None and not args.plan.is_file():
        parser.error(f"plan.md 路径不存在：{args.plan}")
    if args.spec_dir is not None and not args.spec_dir.is_dir():
        parser.error(f"--spec-dir 不是目录：{args.spec_dir}")
    if not args.copy and not args.plan and not args.spec_dir:
        parser.error("需要 copy.md 路径、--plan 或 --spec-dir 之一")

    issues: list[dict] = []

    def add(level: str, kind: str, detail: str) -> None:
        issues.append({"level": level, "type": kind, "detail": detail})

    file_field = None
    platform = args.platform
    tier = args.tier
    commercial = args.commercial
    n_title = n_body = n_comment = n_tags = 0

    if args.copy:
        raw = args.copy.read_text(encoding="utf-8")
        meta = dict(re.findall(r"(平台|字数档|主模板|领域|商业)[：:]\s*([A-Za-z0-9\-]+|是|否)", raw))
        platform = args.platform or {"xiaohongshu": "xiaohongshu", "wechat-tietu": "wechat-tietu"}.get(meta.get("平台", ""), None)
        tier = args.tier or (meta.get("字数档") if meta.get("字数档") in TIERS else None)
        domain = args.domain or meta.get("领域")
        commercial = args.commercial or meta.get("商业") == "是"
        sec = {k: strip_comments(v).strip() for k, v in sections(raw).items()}

        # 标题：新版模板拆成「全文/前段/中段/后段」字段，旧版是整句首行；两种都要读得出
        # field_value 返回 None 才退回首行；返回 "" 说明字段行在但没填，就是没标题
        title_sec = sec.get("标题", "")
        _title = field_value(title_sec, ("全文", "标题"))
        title = first_line(title_sec) if _title is None else _title
        body = sec.get("正文", "")
        tags = re.findall(r"#[^\s#]+", sec.get("标签", ""))
        cover = sec.get("封面主文案", "")
        comment = sec.get("首条评论", "")
        # 承诺会体现在封面与标题上，同样要过合规词表
        promise = field_value(sec.get("承诺", ""), ("主承诺", "承诺")) or ""

        limits = load_json(ASSETS_DIR / "platforms.json").get(platform or "", {}) if platform else {}
        n_title, n_body = count_chars(title), count_chars(re.sub(r"https?://\S+", "", body))
        n_tags = len(tags)
        if not title:
            add("error", "title", "缺少标题")
        elif n_title > args.title_max:
            add("warning", "title", f"标题 {n_title} 字，超过项目默认 {args.title_max} 字")
        if limits.get("title_max") and n_title > limits["title_max"]:
            add("error", "title", f"标题 {n_title} 字，超过{limits['name']}上限 {limits['title_max']} 字")
        if not body:
            add("error", "body", "缺少正文")
        if tier:
            lo, hi = TIERS[tier]
            if not lo <= n_body <= hi:
                add("warning", "body", f"正文 {n_body} 字，不在 {tier}（{lo}～{hi} 字）范围内")
        if limits.get("body_max") and n_body > limits["body_max"]:
            add("error", "body", f"正文 {n_body} 字，超过{limits['name']}上限 {limits['body_max']} 字")
        if tags and not args.tags_min <= len(tags) <= args.tags_max:
            add("warning", "tags", f"标签 {len(tags)} 个，建议 {args.tags_min}～{args.tags_max} 个")
        if limits.get("tags_max") and len(tags) > limits["tags_max"]:
            add("error", "tags", f"标签 {len(tags)} 个，超过{limits['name']}上限 {limits['tags_max']} 个")
        if cover:
            first = first_line(cover)
            if first and count_chars(first) > args.cover_max:
                add("warning", "cover", f"封面主标题 {count_chars(first)} 字，超过 {args.cover_max} 字（大字报可放宽到 20）")

        n_comment = count_chars(comment)
        if not comment and not args.no_comment:
            add("warning", "comment", "缺少首条评论（不需要时加 --no-comment）")
        elif n_comment > args.comment_max:
            add("warning", "comment", f"首条评论 {n_comment} 字，超过项目默认 {args.comment_max} 字")

        full = "\n".join([promise, title, body, cover, comment])
        hits = find(full, ABSOLUTE)
        if hits:
            add("error" if commercial else "warning", "absolute", "绝对化用语：" + "、".join(hits))
        for words, kind, label in [(EFFICACY, "efficacy", "功效宣称"), (FINANCE, "finance", "收益承诺"),
                                   (INDUCE, "induce", "诱导互动")]:
            hits = find(full, words)
            if hits:
                add("error", kind, f"{label}：" + "、".join(hits))
        hits = find(full, profile_banned(args.profile))
        if hits:
            add("error", "banned", "账号禁用词：" + "、".join(hits))
        hits = find(full, FIRST_PERSON)
        if hits:
            add("info", "first-person", "第一人称体验表述（需有用户提供的真实依据）：" + "、".join(hits))
        if domain in SENSITIVE_DOMAINS and not find(full + sec.get("合规标注", ""), DISCLAIMER):
            add("warning", "disclaimer", f"{domain} 属于敏感领域，正文或合规标注里没有找到边界提示语")
        if commercial and "合作" not in (sec.get("合规标注", "") + body):
            add("error", "commercial", "商业内容未标注合作关系")
        if not platform:
            add("info", "platform", "未指定平台，未检查平台上限")
        elif not limits.get("verified"):
            add("info", "platform", f"{limits.get('name', platform)}的上限尚未核实，发布前以 App 实际限制为准")

        file_field = str(args.copy)

    sources = []
    if args.plan is not None:
        sources.append(check_pages("plan", args.plan, plan_pages(args.plan, add), add, commercial, args.profile))
    if args.spec_dir is not None:
        sources.append(check_pages("spec-dir", args.spec_dir, spec_dir_pages(args.spec_dir, add), add, commercial, args.profile))
    if len(sources) == 2:
        compare_sources(sources[0], sources[1], add)
    spec = None
    if sources:
        spec = {"sources": sources,
                "total_pages": len({pg["page"] for src in sources for pg in src["pages"]})}

    report = {"file": file_field, "platform": platform, "tier": tier,
              "counts": {"title": n_title, "body": n_body, "tags": n_tags, "comment": n_comment},
              "issues": issues,
              "errors": sum(i["level"] == "error" for i in issues),
              "warnings": sum(i["level"] == "warning" for i in issues),
              "spec": spec}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(1 if report["errors"] else 0)


if __name__ == "__main__":
    main()
