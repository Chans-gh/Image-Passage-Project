#!/usr/bin/env python3
"""风格锁检查：描述版有没有真写、13 项参数有没有填、最低丰富度够不够。

    python3 check_style_lock.py <项目>/style-lock.md
    python3 check_style_lock.py <项目>/style-lock.md --plan <项目>/plan.md
    python3 check_style_lock.py <项目>/style-lock.md --json

为什么单独一个脚本、不并进 `gate`：两者失败的含义不同。
`gate` 不过，是「成品不该交付」；风格锁不过，是「**不要开始出图**」。
风格锁是逐页出图的前置条件，查的是「参数填没填、描述版是不是占位符」，
不涉及成品图。混进 `gate` 会让「还没出图」和「图出了但有缺陷」这两种状态
共用一个出口，报错时说不出卡在哪一步。所以分开，由 `workflow.md` ⑥ 单独跑。

查六类：
  1. 描述版：缺失、空、仍是模板占位句、字数不在 80～160、读不出底色或密度
  2. 参数表：13 项缺行、空值、值等于模板原文（= 没填）、第 1 项没有 V 编号
  3. 最低丰富度：第 4、7 两项合计不足 4 类可视化元素，或声明的类数与实际编号数不符
  4. 精确版：HEX 格式非法、行数不足
  5. 自述字数与实测不符（「写了 N 字」但实际不是 N）
  6. 文件里仍写着「没有脚本校验本文件」——本脚本存在后这句话已不成立

**怎么判断「没填」**：直接与 `templates/style-lock.md` 的同名项逐字比对。
实例是从模板复制来的，值一字未改就是没填。这比猜「像不像占位符」可靠，
也不会把 `（按 L 可变）`「（本条无状态色）」这类合法注明误判成占位符。

字数口径与 `check_copy.py` 一致：非空白字符各计 1，不计空格与换行。
这是内部一致性口径，不代表任何外部平台的计数方式。

报告「承接证据」时只列 `plan.md` 的「参照视觉基调」与「承接与放弃」原文，
不做语义判断——描述版承接得对不对，只能人看。

不读图片、不判断成品好坏、不改文件名次。只依赖标准库。退出码：有 error 为 1。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import TEMPLATES_DIR, load_json  # noqa: E402

DG_MIN, DG_MAX = 80, 160
TEMPLATE = TEMPLATES_DIR / "style-lock.md"

# 第 4 项的材质、纹理强度，与第 7 项的结构元素清单，共同构成「可视化元素」
PARAM_NAMES = {
    1: "风格", 2: "渲染模式", 3: "色彩", 4: "背景", 5: "字体",
    6: "版心与网格", 7: "图形", 8: "图片处理", 9: "强调",
    10: "密度", 11: "组件", 12: "角色", 13: "文字规范",
}

# 第 13 项是通用文字规范（中英文加空格、半角数字、全角标点、不放 emoji），
# 全项目一致，本来就不该改。它与模板逐字相同是**正确填写**，不能当成没填。
# 其余各项的值都是本项目的参数，等于模板就说明没动笔。
FIXED_PARAMS = {13}

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"

# 底色：描述版里得能看出深浅或色相，否则读者说不出「深还是浅」。
# 两个单字必须加边界，否则会把非颜色词当成颜色：
#   「留白」「空白」「明白」里的「白」是密度词与常用词；
#   「粗黑体」里的「黑」是字体名，不是底色；
#   「白字标签」里的「白」是文字颜色，也不是底色。
GROUND_RE = re.compile(
    r"(?<![留空])白(?!字|菜)|黑(?!体)|米|黄|灰|蓝|红|绿|紫|橙|粉|青|棕|褐|"
    r"卡其|牛皮|奶油|宣纸|象牙|石墨|炭|雾|暖|冷|深|浅|暗|亮"
)
# 密度：得能看出「密还是疏」
DENSITY_WORDS = ("密", "疏", "留白", "紧凑", "满版", "克制", "铺满", "拥挤",
                 "宽松", "呼吸", "空", "紧")

# 只写了「（按 L 可变）」「（本条无状态色）」这类注明、没有实际取值。
# 名字不叫 LEGAL_NOTE：它匹配的正是**不算填完**的写法——注明是解释，不是参数值。
NOTE_INSTEAD_OF_VALUE = re.compile(r"^[（(](按\s*[A-Za-z0-9]+\s*可变|本条[^）)]{0,20})[）)]$")

STALE_CLAIMS = ("没有脚本校验本文件", "没有脚本校验", "无脚本校验")


def read_sections(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    cur = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            cur = line[3:].strip()
            out[cur] = []
        elif cur:
            out[cur].append(line)
    return out


def find_section(sections: dict[str, list[str]], head: str) -> list[str]:
    """按前缀找小节——标题后面常带「（逐字粘贴进提示词）」这类括注。"""
    for k, v in sections.items():
        if k.startswith(head):
            return v
    return []


def read_fence(lines: list[str]) -> str:
    """取第一个 ``` 代码块的内容。"""
    buf: list[str] = []
    inside = False
    for line in lines:
        if line.strip().startswith("```"):
            if inside:
                return "\n".join(buf).strip()
            inside = True
            continue
        if inside:
            buf.append(line)
    return "\n".join(buf).strip()


def read_params(lines: list[str]) -> dict[int, str]:
    """读 13 项参数表：| # | 参数 | 锁定值 |。"""
    rows: dict[int, str] = {}
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 3:
            continue
        m = re.fullmatch(r"(\d{1,2})", cells[0])
        if m:
            rows[int(m.group(1))] = cells[2]
    return rows


def read_hex_rows(lines: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 3:
            continue
        if cells[0] in ("颜色名", "") or set(cells[0]) <= set("-: "):
            continue
        rows.append(cells)
    return rows


def count_chars(s: str) -> int:
    """与 check_copy.py 同口径：非空白字符各计 1。"""
    return sum(1 for ch in s if not ch.isspace())


def plain(s: str) -> str:
    """去掉 Markdown 的强调与行内代码标记，只留可读文本。

    参数值常写成 `**V02 信息手稿** · 牛皮纸感`，带标记就没法和模板逐字比对。
    """
    return re.sub(r"\*\*|__|`", "", s).strip()


def count_elements(v4: str, v7: str) -> tuple[int, int | None, list[str]]:
    """第 4、7 两项合计几类可视化元素。

    第 7 项优先数圈数字；没有圈数字就返回 None（数不出来，交人工），
    不退化成数顿号——「线条：1–3px 直边」这类子字段会被误算成元素。
    第 4 项的材质、纹理强度各算 1 类，值为「无」不计。
    """
    parts: list[str] = []
    n4 = 0
    for field, label in ((r"材质[:：]\s*([^·]*)", "材质"), (r"纹理强度[:：]\s*([^·]*)", "纹理")):
        m = re.search(field, v4)
        val = (m.group(1).strip() if m else "")
        if val and not val.startswith("无"):
            n4 += 1
            parts.append(label)

    n7 = sum(1 for ch in v7 if ch in CIRCLED)
    if n7:
        parts.append(f"结构元素 {n7} 类")

    claim = None
    m = re.search(r"[（(]\s*[≥>]?\s*(\d+)\s*类\s*[)）]", v7)
    if m:
        claim = int(m.group(1))
    return n4 + n7, claim, parts


def own_claims(text: str) -> list[int]:
    """文件里自己写的「N 字」。两种写法都要认：
    「字数 157（含标点…）」与「（152 字，…）」——只认后者会漏掉前者，
    而「字数 N」恰恰是最常见的写法。

    但「描述版字数 80～160」是在写**区间**，不是声明实测值，必须排除；
    否则会把下限当成实测字数报出来（80 与 157 差得离谱，反而淹没真问题）。

    同理，「每页文字 ≤40 字」「正文不超过 800 字」写的是**上限**，不是自述值。
    这类写法出现在参数表里，被当成声明就会拿 40 去比描述版的 157～160，
    报一条永远消不掉的提醒。故先看数字前的限定词，命中上限语义就跳过。
    """
    limit_before = re.compile(r"(?:[≤<≥>]\s*|不超过\s*|上限\s*|最多\s*|至少\s*|不少于\s*)$")
    out: list[int] = []
    for m in re.finditer(r"(\d{2,3})\s*字", text):
        before = text[max(0, m.start() - 8):m.start()]
        if limit_before.search(before):
            continue
        out.append(int(m.group(1)))
    out += [int(m) for m in re.findall(r"字数\s*约?\s*(\d{2,3})(?!\s*[～~—\-至到])", text)]
    return out


def check(lock: Path, plan: Path | None = None) -> dict:
    text = lock.read_text(encoding="utf-8")
    sections = read_sections(text)
    issues: list[dict] = []

    def add(level: str, field: str, detail: str) -> None:
        issues.append({"level": level, "field": field, "detail": detail})

    # —— 预期值：模板原文，用来判「没填」——
    tpl_text = TEMPLATE.read_text(encoding="utf-8") if TEMPLATE.exists() else ""
    tpl_params = read_params(find_section(read_sections(tpl_text), "参数"))
    tpl_desc = read_fence(find_section(read_sections(tpl_text), "描述版"))

    # —— 一、描述版 ——
    desc = read_fence(find_section(sections, "描述版"))
    n_chars = count_chars(desc)
    desc_placeholder = False
    if not find_section(sections, "描述版"):
        add("error", "描述版", "没有「## 描述版」一节。缺少这一段，提示词第 2 层（风格要求）就没有来源。")
    elif not desc:
        add("error", "描述版", "描述版的代码块是空的。80～160 字的风格描述是这一节唯一的内容。")
        desc_placeholder = True
    elif desc == tpl_desc or desc.startswith("（在此写") or "在此写一段" in desc or "必须覆盖风格" in desc:
        add("error", "描述版", "仍是模板占位句，一个字没改。这段会被逐字粘进提示词，等于每页都在传达「请在此写一段风格描述」。")
        desc_placeholder = True
    elif desc.lstrip().startswith(("（在此写", "(")):
        add("error", "描述版", "以括号开头，像是没删干净的提示语。先整段删掉再写自己的内容。")
        desc_placeholder = True

    length_ok = True
    if desc and not desc_placeholder:
        if not (DG_MIN <= n_chars <= DG_MAX):
            length_ok = False
            add("error", "描述版字数",
                f"实测 {n_chars} 字（非空白字符），超出 {DG_MIN}～{DG_MAX}。"
                + ("太短，覆盖不到底色、字体、线条、密度这四类信息。" if n_chars < DG_MIN
                   else "太长，逐字粘进提示词会挤占版式与文字的篇幅。"))
        if not GROUND_RE.search(desc):
            add("error", "描述版底色", "读不出底色。至少写清主调是深色还是浅色、什么色相。")
        if not any(w in desc for w in DENSITY_WORDS):
            add("warning", "描述版密度", "没有密度类的词（密、疏、留白、紧凑……）。看这段的人说不出「密还是疏」。")

        # 自述字数与实际不符——「写了 N 字」这类可数事实必须实测。
        # 字数已报 error 时不再报这一条：同一个根因不报两遍。
        for claimed in (own_claims(text) if length_ok else []):
            if claimed != n_chars:
                add("warning", "自述字数",
                    f"文件里写「{claimed} 字」，实测 {n_chars} 字（非空白字符）。"
                    "字数口径不同时会差几个字，以本脚本的口径为准，或把这一句删掉。")
                break

    # —— 二、参数 13 项 ——
    params = read_params(find_section(sections, "参数"))
    missing_rows = [i for i in PARAM_NAMES if i not in params]
    if missing_rows:
        add("error", "参数缺行", "缺少第 " + "、".join(str(i) for i in missing_rows) + " 项。13 项要齐。")

    empty_fields: list[str] = []
    placeholder_fields: list[str] = []
    unfilled: set[int] = set()  # 空值或占位符的项号；后续检查跳过它们，避免一个毛病报两遍
    for idx, name in PARAM_NAMES.items():
        if idx not in params:
            continue
        val = plain(params[idx])
        tpl_val = plain(tpl_params.get(idx, ""))
        raw = params[idx].strip()
        if not val or val in ("·", "|"):
            empty_fields.append(f"第 {idx} 项 {name}")
            unfilled.add(idx)
        elif idx in FIXED_PARAMS:
            continue  # 通用规范，与模板一致是正确的
        elif tpl_val and val == tpl_val:
            placeholder_fields.append(f"第 {idx} 项 {name}")
            unfilled.add(idx)
        elif NOTE_INSTEAD_OF_VALUE.match(raw):
            placeholder_fields.append(f"第 {idx} 项 {name}")
            unfilled.add(idx)
        elif re.fullmatch(r"[（(][^）)]{12,}[）)]", raw) and "写" in raw:
            placeholder_fields.append(f"第 {idx} 项 {name}")
            unfilled.add(idx)

    if empty_fields:
        add("error", "参数空值", "；".join(empty_fields) + " 还没填。空着的项在出图时只能靠模型自己猜，每页都会猜得不一样。")
    if placeholder_fields:
        add("error", "参数占位符",
            "；".join(placeholder_fields) + " 仍是模板原文，等于没填。"
            "模板里的「（……）」是提示语，要整段替换成本项目的实际取值。")

    v1 = plain(params.get(1, ""))
    v_code = ""
    m = re.search(r"V(\d{2})", v1) if 1 not in unfilled else None
    if m:
        v_code = "V" + m.group(1)
        if not 1 <= int(m.group(1)) <= 12:
            add("error", "第 1 项风格", f"{v_code} 不在 V01～V12 里。编号见 visual-system.md §二。")
        words = [w for w in re.split(r"[·、,，\s]+", v1.replace(v_code, "")) if len(w) >= 2]
        if len(words) < 3:
            add("warning", "第 1 项风格",
                f"只写了 {v_code} 和 {len(words)} 个视觉词。至少 3 个，否则后面对不上「这张图是哪一款」。")
    elif v1 and 1 not in unfilled:
        add("error", "第 1 项风格", f"「{v1}」里没有 V 编号。主风格必须是 V01～V12 之一。")

    # —— 三、最低丰富度 ——
    total, claim, parts = count_elements(params.get(4, ""), params.get(7, ""))
    if 4 in unfilled or 7 in unfilled:
        pass  # 项本身没填，上面已报过，不再数类数
    elif not any(ch in params.get(7, "") for ch in CIRCLED):
        add("warning", "最低丰富度",
            "第 7 项没有用 ①②③ 编号列出结构元素，数不出类数。"
            "（visual-system.md 第五节要求第 4、7 两项合计 ≥4 类可视化元素）")
    elif total < 4:
        add("error", "最低丰富度",
            f"第 4、7 两项合计只有 {total} 类（{'＋'.join(parts) or '无'}），低于 4 类。"
            "整页只有大字加底色会被质检 E 节判不通过。")
    if claim is not None and 7 not in unfilled and claim != sum(
        1 for ch in params.get(7, "") if ch in CIRCLED
    ):
        add("warning", "类数声明",
            f"第 7 项声称「{claim} 类」，实际编号 {sum(1 for ch in params.get(7, '') if ch in CIRCLED)} 个。")

    # —— 四、精确版 ——
    hex_rows = read_hex_rows(find_section(sections, "精确版"))
    if not hex_rows:
        add("warning", "精确版", "没有颜色行。api 路线需要它来稳定配色。")
    else:
        if len(hex_rows) < 4:
            add("warning", "精确版", f"只填了 {len(hex_rows)} 行，至少要有底色、文字、主色、强调四行。")
        bad = []
        for cells in hex_rows:
            hexval = cells[1].strip("` ")
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", hexval):
                bad.append(f"{cells[0] or '(未命名)'} → {hexval or '(空)'}")
        if bad:
            add("error", "精确版 HEX", "格式不对：" + "；".join(bad) + "。要写 #RRGGBB。")

        known = set()
        try:
            data = load_json(TEMPLATES_DIR.parent / "assets" / "colors.json")
            for group in data.get("groups", {}).values():
                known.update(group)
        except Exception:  # noqa: BLE001 - 颜色表缺失不该阻断检查
            known = set()
        if known:
            unmatched = [c[0] for c in hex_rows
                         if c[0] and not any(c[0] in k or k in c[0] for k in known)]
            if len(unmatched) == len([c for c in hex_rows if c[0]]):
                add("warning", "颜色名",
                    "精确版里的颜色名在 assets/colors.json 里一个都找不到："
                    + "、".join(unmatched[:6]) + "。若是自定义色请确认第 3 项也用了同名。")

    # —— 五、文件自述过期 ——
    for claim_text in STALE_CLAIMS:
        if claim_text in text:
            add("warning", "文件说明过期",
                f"文件里还写着「{claim_text}」。本脚本已能校验，这句话现在不成立，"
                "删掉或改成指向 `check_style_lock.py`。")
            break

    # —— 六、plan.md 证据（不判语义）——
    plan_evidence: dict[str, str] = {}
    if plan and plan.exists():
        ptxt = plan.read_text(encoding="utf-8")
        for key in ("参照视觉基调", "承接与放弃"):
            m = re.search(rf"^\|[^|\n]*{key}[^|\n]*\|([^\n]*)\|\s*$", ptxt, re.M)
            if m:
                plan_evidence[key] = plain(m.group(1))
        if "参照视觉基调" in plan_evidence:
            ref = plan_evidence["参照视觉基调"]
            if ref and "无参照" not in ref and not plan_evidence.get("承接与放弃"):
                add("warning", "承接与放弃",
                    "plan.md 写了「参照视觉基调」，但没有「承接与放弃」一行。"
                    "承接了哪几项、放弃了哪几项，必须写明——不写等于没做策划。")

    errors = sum(1 for i in issues if i["level"] == "error")
    warnings = sum(1 for i in issues if i["level"] == "warning")
    return {
        "file": str(lock),
        "description": {
            "chars": n_chars,
            "placeholder": desc_placeholder,
            "range": f"{DG_MIN}～{DG_MAX}",
            # 占位句里含「底色」「密度」这些词本身，判不出真假，一律给 None 而不是 True
            "ground": (bool(GROUND_RE.search(desc))
                       if desc and not desc_placeholder else None),
            "density": (any(w in desc for w in DENSITY_WORDS)
                        if desc and not desc_placeholder else None),
        },
        "params": {
            "filled": len(PARAM_NAMES) - len(missing_rows) - len(empty_fields) - len(placeholder_fields),
            "missing_rows": missing_rows,
            "empty": empty_fields,
            "placeholder": placeholder_fields,
            "v": v_code,
            "counted": 4 not in unfilled and 7 not in unfilled,
        },
        "richness": {"total": total, "claimed": claim, "parts": parts},
        "hex_rows": len(hex_rows),
        "plan": plan_evidence,
        "issues": issues,
        "errors": errors,
        "warnings": warnings,
    }


def _mark(v: bool | None) -> str:
    """None = 判不出（占位句里本来就有「底色」两个字），不要显示成 ✗ 或 ✓。"""
    return "—" if v is None else ("✓" if v else "✗")


def main() -> int:
    ap = argparse.ArgumentParser(description="风格锁检查")
    ap.add_argument("lock", type=Path, help="<项目>/style-lock.md")
    ap.add_argument("--plan", type=Path, default=None, help="<项目>/plan.md，用于对照承接记录")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    if not args.lock.exists():
        print(f"找不到文件：{args.lock}", file=sys.stderr)
        return 1

    r = check(args.lock, args.plan)

    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 1 if r["errors"] else 0

    d = r["description"]
    print(f"文件：{r['file']}")
    print(f"  描述版：{d['chars']} 字（{d['range']}）"
          f"　底色{_mark(d['ground'])}　密度{_mark(d['density'])}"
          f"　{'占位符未替换' if d['placeholder'] else '已填写'}")
    p = r["params"]
    print(f"  参数：{p['filled']}/13 已填　主风格 {p['v'] or '未填'}")
    ri = r["richness"]
    print(f"  最低丰富度：{ri['total']} 类" if r["params"]["counted"] else "  最低丰富度：—（第 4 或第 7 项未填）"
          + (f"（{'＋'.join(ri['parts'])}）" if ri["parts"] else "")
          + (f"　声明 {ri['claimed']} 类" if ri["claimed"] else ""))
    print(f"  精确版：{r['hex_rows']} 行颜色")
    if "参照视觉基调" in r["plan"]:
        print(f"  参照视觉基调：{r['plan']['参照视觉基调']}")
        if r["plan"].get("承接与放弃"):
            print(f"  承接与放弃：{r['plan']['承接与放弃']}")

    if not r["issues"]:
        print("  没有发现问题。")
    for it in r["issues"]:
        tag = "错误" if it["level"] == "error" else "提醒"
        print(f"  [{tag}] {it['field']}：{it['detail']}")
    print(f"  错误 {r['errors']}，提醒 {r['warnings']}")
    return 1 if r["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
