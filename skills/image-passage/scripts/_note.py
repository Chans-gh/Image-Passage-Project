"""笔记文本清洗与数值解析，对应 references/note-contract.md §三之二。

两个平台的取数脚本共用。**只做清洗，不做判断**：不判断内容好坏，
不判断热度，不补任何页面上没有的字段。

只依赖 Python 标准库。
"""
from __future__ import annotations

import html
import re

# 零宽字符：微信话题标签后常带一串，小红书也有
ZERO_WIDTH = re.compile(r"[\u200b\u200c\u200d\ufeff]")
# 连续三个以上换行压成两个
BLANK_RUN = re.compile(r"\n{3,}")

# '24.8K' / '1.2万' / '10万+'
_SHORT = [
    (re.compile(r"^(\d+(?:\.\d+)?)\s*[Kk]$"), 1_000),
    (re.compile(r"^(\d+(?:\.\d+)?)\s*[Ww]$"), 10_000),
    (re.compile(r"^(\d+(?:\.\d+)?)\s*[Mm]$"), 1_000_000),
    (re.compile(r"^(\d+(?:\.\d+)?)\s*万\+?$"), 10_000),
    (re.compile(r"^(\d+(?:\.\d+)?)\s*亿\+?$"), 100_000_000),
]
_PLAIN = re.compile(r"^\d+(?:,\d{3})*$")


def parse_count(raw: str) -> tuple[int | None, str]:
    """把页面上的互动数写法转成 (值, 精度)。

    '627' → (627, 'exact')；'2,044' → (2044, 'exact')；
    '24.8K' / '1.2万' / '10万+' → (下限, 'approx')。
    空值返回 (None, 'missing')。

    **按值判断，不按字段判断**：同一篇笔记里四种写法可能混着出现。
    """
    s = (raw or "").strip()
    if not s:
        return None, "missing"
    if _PLAIN.match(s):
        return int(s.replace(",", "")), "exact"
    for pattern, unit in _SHORT:
        m = pattern.match(s)
        if m:
            return int(float(m.group(1)) * unit), "approx"
    return None, "missing"


def metric_display(metrics: dict, key: str) -> tuple[int, bool]:
    """展示/导出用的取值：**缺失一律按 0**，返回 `(值, 是否兜底)`。

    `metrics` 是 `{指标: {value, precision, source}}`。取不到值（`None`、
    空串、`missing` / `unsupported`）时返回 `(0, True)`，让终端表格、
    JSON 导出、下游图表都有一个可直接参与运算的数字，不必再判 `None`。

    **只用于展示与导出，绝不可参与 CES 判定。** 把缺失算成 0 会让
    「看不到」变成「不火」：数据全缺的笔记 CES 会算成 0、四项「齐全」，
    直接判 `not_viral` 并关掉拆解闸门。判定侧走 `check_viral.ces_score`，
    那里把缺失记为 missing（下限）。规则见 `viral-detection.md` §九。

    返回的第二项就是给下游分辨「真 0 赞」和「没取到」用的——0 赞是
    结论，兜底的 0 不是。
    """
    entry = (metrics or {}).get(key) or {}
    raw = entry.get("value")
    if isinstance(raw, str):
        raw, _ = parse_count(raw)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return 0, True
    return int(raw), False


def display_fill(metrics: dict) -> dict[str, dict]:
    """给每条指标补上 `display`（数值，缺失为 0）与 `display_filled`（是否兜底）。

    导出 JSON 时用它，让下游不必对 `null` 做防御。原始 `value` / `precision`
    原样保留，判定与审计仍按那一份。
    """
    out: dict[str, dict] = {}
    for key, entry in (metrics or {}).items():
        value, filled = metric_display(metrics, key)
        out[key] = {**(entry or {}), "display": value, "display_filled": filled}
    return out


def clean_wechat_desc(raw: str) -> tuple[str, list[str], list[str]]:
    """清洗微信 `desc`。返回 (正文, 话题列表, 处理说明)。

    实测的清洗顺序，**顺序不能换**：

    1. `\\x26` → `&`（第一层编码）
    2. `\\x0a` → 真换行
    3. `html.unescape`（第二层编码）
    4. **先清 HTML 标签**——标签的 style 里带 `#576b95`，
       不先清掉，按 `#` 切标签段会被这个颜色值带偏
    5. 去零宽字符，否则话题名会带着 `\\u200b`
    6. 从第一个 `#` 起算标签段，按 `#` 切
    """
    notes: list[str] = []
    s = raw.replace("\\x26", "&").replace("\\x0a", "\n")
    s = html.unescape(s)
    s = re.sub(r"<[^>]+>", "", s)
    if ZERO_WIDTH.search(s):
        notes.append("删除零宽字符")
    s = ZERO_WIDTH.sub("", s)

    i = s.find("#")
    body_raw, tag_raw = (s, "") if i < 0 else (s[:i], s[i:])
    tags = [t.strip() for t in tag_raw.split("#") if t.strip()]
    body = BLANK_RUN.sub("\n\n", body_raw).strip()
    if tags:
        notes.append(f"正文剔除 {len(tags)} 个话题标签")
    return body, tags, notes


def clean_xhs_desc(raw: str, tag_list: list[str] | None = None) -> tuple[str, list[str], list[str]]:
    """清洗小红书 `desc`。返回 (正文, 话题列表, 处理说明)。

    小红书的标签写在正文里，形态是 `#话题[话题]#`。
    **有 `tagList` 就用它**——正文里的后缀容易抽脏（会抽出
    `衣物收纳小窍门[话题]`），`tagList[].name` 是干净的。
    """
    notes: list[str] = []
    s = (raw or "").replace("\\n", "\n")
    if ZERO_WIDTH.search(s):
        notes.append("删除零宽字符")
    s = ZERO_WIDTH.sub("", s)

    if tag_list:
        tags = [t.strip() for t in tag_list if t and t.strip()]
        notes.append("话题取自 tagList")
        # 仍要把它从正文里剔掉，否则字数虚高
        s = re.sub(r"#\s*[^#\s]{0,30}?\[话题\]#", "", s)
    else:
        tags = [t.strip() for t in re.findall(r"#([^#\s]{1,30}?)\[话题\]#", s)]
        s = re.sub(r"#\s*[^#\s]{0,30}?\[话题\]#", "", s)
        if tags:
            notes.append("话题从正文抽出（无 tagList）")

    body = BLANK_RUN.sub("\n\n", s).strip()
    return body, tags, notes
