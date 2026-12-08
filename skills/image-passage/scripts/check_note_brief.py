#!/usr/bin/env python3
"""图文规格检查：六节是否齐、页数对不对、有没有混进「可复用信息」。

    python3 check_note_brief.py <项目>/note-brief.md --record <项目>/inputs/note-*.md
    python3 check_note_brief.py <项目>/note-brief.md --page-count 5 --json

规格是交给生图的固定范式（references/note-brief.md）。本脚本查两件事：

  一、**范式完整性**：六节齐不齐、页数对不对、每页六列全不全、图上文字有没有逐条列、
      数字有没有标出处、缺口有没有落到「对生成的影响」。
  二、**不许混进归纳**：模板与分类编号（T01/H05/V03/L14/C06/E02/D04/R01/I01…）、
      「可复用」「通用」「一般来说」「通常」这类归纳语气、「建议采用」「可借鉴」
      这类对别的内容的评价，以及「应采用…」这类风格建议。

第二条是重点：规格只放本条数据。归纳放拆解报告，不进生图输入。

不读图、不判断内容好坏。只依赖标准库。退出码：有 error 时为 1。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SECTIONS = ["源信息", "整篇", "逐页规格", "数字与专名", "缺口对生成的影响", "生成约束"]

REQUIRED_META = ["platform", "url", "captured_at", "page_count", "capture_status", "title", "gaps"]
REQUIRED_WHOLE = ["claim", "supports", "reader", "emotion", "tone"]
REQUIRED_CONSTRAINT = ["画幅", "页数上限", "每页文字上限", "画面锚点"]

# 跨篇分类编号：出现在规格里说明在引用归纳而不是本条数据
CODE_PAT = re.compile(
    r"(?<![A-Za-z0-9])(?:D\d{2}|R\d{2}|I\d{2}|T\d{2}|H\d{2}|V\d{2}|L\d{2}|C\d{2}|E\d{2}|F\d|S[0-4]|W\d|K\d)(?![0-9])"
)
# 归纳语气
GENERIC_PAT = re.compile(r"可复用|通用做法|通用规律|一般来说|一般而言|通常|这类内容|套路|模板化|放之四海")
# 对别的内容的评价 / 风格建议（不是本条数据）
ADVICE_PAT = re.compile(r"建议采用|可借鉴|值得学习|值得借鉴|应采用|宜采用|推荐使用")


def read_sections(text: str) -> dict[str, list[str]]:
    """按 `## 标题` 切块；标题形如「一 源信息」「二 整篇」，去掉序号后作键。"""
    out: dict[str, list[str]] = {}
    cur = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            name = line[3:].strip()
            name = re.sub(r"^[一二三四五六七八九十]+\s*[、.]?\s*", "", name).strip()
            cur = name
            out[cur] = []
        elif cur:
            out[cur].append(line)
    return out


def read_kv(lines: list[str]) -> dict[str, str]:
    kv: dict[str, str] = {}
    for line in lines:
        m = re.match(r"^\s*-\s*(\S+?)\s*:\s*(.*?)\s*$", line)
        if m:
            kv[m.group(1)] = re.sub(r"<!--.*?-->", "", m.group(2)).strip()
    return kv


def read_table(lines: list[str], cols: int) -> list[list[str]]:
    rows = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < cols:
            continue
        if set(cells[0]) <= set("-: ") or cells[0] in ("页", "值", "缺口"):
            continue
        rows.append(cells)
    return rows


def scan_text(text: str, where: str, err, warn) -> None:
    """在正文里找不该出现的归纳痕迹。

    先剥掉 HTML 注释——模板里用注释写填写说明，说明文字本身提到这些词，不算违规。
    """
    body = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    # 十六进制色值形如 #F7F4EF，会被编号正则误判成 F7，先剥掉
    body = re.sub(r"#[0-9A-Fa-f]{3,8}\b", "", body)

    # 编号：逐处报，但同一编号只报一次
    seen = set()
    for m in CODE_PAT.finditer(body):
        code = m.group(0)
        if code in seen:
            continue
        seen.add(code)
        err("reusable-code", where,
            f"出现分类编号「{code}」；规格只放本条数据，编号属于跨篇归纳，应改成具体描述")

    m = GENERIC_PAT.search(body)
    if m:
        err("generic-tone", where,
            f"出现归纳语气「{m.group(0)}」；规格不写「一般来说」这类套用，只写本条事实")

    m = ADVICE_PAT.search(body)
    if m:
        err("advice", where,
            f"出现对别的内容的评价「{m.group(0)}」；规格不评价、不建议，只描述本条")


def check(path: Path, page_count: int | None) -> dict:
    text = path.read_text(encoding="utf-8")
    secs = read_sections(text)
    issues: list[dict] = []

    def err(code, where, detail):
        issues.append({"level": "error", "code": code, "field": where, "detail": detail})

    def warn(code, where, detail):
        issues.append({"level": "warning", "code": code, "field": where, "detail": detail})

    # ── 一、六节齐全 ──
    for name in SECTIONS:
        if name not in secs:
            err("missing-section", name, f"缺「{name}」一节；六节固定，不能省")

    # ── 第一节 源信息 ──
    meta = read_kv(secs.get("源信息", []))
    for k in REQUIRED_META:
        if not meta.get(k, "").strip():
            err("missing-field", "源信息", f"必填：{k} 为空")

    # 页数与记录核对
    pc = meta.get("page_count", "").strip()
    if pc and not pc.isdigit():
        err("bad-page-count", "源信息", f"page_count「{pc}」应为整数")
    elif pc.isdigit():
        if page_count is not None and int(pc) != page_count:
            err("page-count-mismatch", "源信息",
                f"规格写 {pc} 页，契约记录是 {page_count} 页，二者必须一致")
        if not (1 <= int(pc) <= 30):
            err("page-count-range", "源信息", f"page_count {pc} 超出合理范围")

    gaps = meta.get("gaps", "").strip()
    if not gaps:
        err("missing-field", "源信息", "gaps 必填；没有缺口也要写「无」")

    # ── 第二节 整篇 ──
    whole = read_kv(secs.get("整篇", []))
    for k in REQUIRED_WHOLE:
        if not whole.get(k, "").strip():
            err("missing-field", "整篇", f"必填：{k} 为空")

    claim = whole.get("claim", "")
    if claim and not re.search(r"[「《\"'].+?[」》\"']", claim):
        err("claim-no-source", "整篇",
            "claim 必须附原文出处（用「」引出原句）；自己概括的主张不能当事实")

    # ── 第三节 逐页规格 ──
    pages = read_table(secs.get("逐页规格", []), 6)
    if not pages:
        err("no-pages", "逐页规格", "逐页规格表为空")
    else:
        if pc.isdigit() and len(pages) != int(pc):
            err("pages-count-mismatch", "逐页规格",
                f"表里 {len(pages)} 行，page_count 是 {pc}；页数必须相等")
        seq = []
        for row in pages:
            page, pos, subject, what, onimg, comp = row[:6]
            m = re.match(r"^P(\d+)$", page)
            if not m:
                err("bad-page-label", "逐页规格", f"页码「{page}」应为 P1、P2…")
                continue
            seq.append(int(m.group(1)))
            if pos not in ("首", "中", "末"):
                err("bad-position", page, f"{page} 位置「{pos}」只能是 首/中/末")
            if not subject:
                err("empty-cell", page, f"{page} 画面主体为空")
            if not what:
                err("empty-cell", page, f"{page}「本页要说什么」为空")
            if not onimg:
                err("empty-onimage", page, f"{page} 图上文字为空；没有文字也要写「无」")
            if not comp:
                err("empty-cell", page, f"{page} 画面构成为空")
            else:
                # 画面构成只写看到的，不能是建议
                # 「不是同一张图」「不出现文字」这类客观否定不算建议，先剥掉再判
                probe = re.sub(r"不是同一张图|不是同一页|不出现|未见|无文字", "", comp)
                # 排掉「对应」「相应」「适应」这类正常用词，只抓真正的建议语气
                if re.search(r"(?<![对相适响供反])应(?!用|该图片)|建议|(?<![便适])宜(?!家)|可以采|最好", probe):
                    err("composition-as-advice", page,
                        f"{page} 画面构成写成建议了（「{comp[:24]}」）；只写原图看到的元素与位置")
        if seq and seq != list(range(1, len(seq) + 1)):
            err("page-seq-gap", "逐页规格",
                f"页码应为 P1..P{len(seq)} 连续，实际 {['P'+str(i) for i in seq]}")

    # ── 第四节 数字与专名 ──
    nums = read_table(secs.get("数字与专名", []), 3)
    for row in nums:
        val, src, use = row[0], row[1], row[2]
        if not (re.match(r"^P\d+", src) or "正文" in src):
            err("number-no-source", "数字与专名",
                f"数字「{val}」的出处页「{src}」应写成 P1、P2…，或注明「正文（不出现于图上）」")
        if not use:
            warn("number-no-use", "数字与专名", f"数字「{val}」没写用途")

    # ── 第五节 缺口 → 影响 ──
    impact = read_table(secs.get("缺口对生成的影响", []), 3)
    if gaps and gaps != "无" and not impact:
        err("gaps-not-mapped", "缺口对生成的影响",
            f"第一节写了缺口（{gaps[:20]}…），第五节却为空；每个缺口都要写影响哪页、怎么处理")
    if gaps == "无" and impact:
        warn("impact-without-gap", "缺口对生成的影响",
             "第一节 gaps 写「无」，第五节却有条目，二者不一致")
    for row in impact:
        if not re.search(r"P\d+|全部|全篇|所有页|—|-", row[1]):
            warn("impact-no-page", "缺口对生成的影响",
                 f"缺口「{row[0][:16]}」没写影响哪一页；影响全部就写「全部」")

    # ── 第六节 生成约束 ──
    cons = read_kv(secs.get("生成约束", []))
    for k in REQUIRED_CONSTRAINT:
        if not cons.get(k, "").strip():
            err("missing-field", "生成约束", f"必填：{k} 为空")

    # ── 二、不许混进归纳 ──
    scan_text(text, "全文", err, warn)

    return {
        "file": str(path),
        "page_count": int(pc) if pc.isdigit() else None,
        "pages": len(pages),
        "numbers": len(nums),
        "gaps": len(impact),
        "issues": issues,
        "errors": sum(1 for i in issues if i["level"] == "error"),
        "warnings": sum(1 for i in issues if i["level"] == "warning"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="图文规格检查")
    ap.add_argument("brief", type=Path, help="note-brief.md")
    ap.add_argument("--record", type=Path, help="对应的契约记录，用来核对页数")
    ap.add_argument("--page-count", type=int, help="没有记录时直接给页数")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not args.brief.exists():
        print(f"找不到文件：{args.brief}", file=sys.stderr)
        return 1

    pc = args.page_count
    if pc is None and args.record:
        if not args.record.exists():
            print(f"找不到文件：{args.record}", file=sys.stderr)
            return 1
        m = re.search(r"^-\s*media_count:\s*(\d+)", args.record.read_text(encoding="utf-8"), re.M)
        pc = int(m.group(1)) if m else None

    r = check(args.brief, pc)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(f"文件：{r['file']}")
        print(f"  页数：{r['pages']}（记录 {pc if pc is not None else '未给'}）"
              f"　数字 {r['numbers']} 条　缺口 {r['gaps']} 条")
        if not r["issues"]:
            print("  没有发现问题。")
        for it in r["issues"]:
            tag = "错误" if it["level"] == "error" else "提醒"
            print(f"  [{tag}] {it['field']}：{it['detail']}")
        print(f"  错误 {r['errors']}，提醒 {r['warnings']}")
    return 1 if r["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
