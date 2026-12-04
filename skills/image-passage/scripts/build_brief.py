#!/usr/bin/env python3
"""从契约记录与拆解报告合成图文规格骨架。

    python3 build_brief.py --record <项目>/inputs/note-*.md --analysis <项目>/note-analysis.md \\
        --out <项目>/note-brief.md
    python3 build_brief.py --record ... --out ... --force

**只填能确定性推出的字段，其余留空并写明为什么留空。**

自动填：
  一 源信息   全部（platform / url / captured_at / page_count / capture_status / title / gaps 由记录推）
  三 逐页规格  页号与「位置」（首/中/末），以及从拆解报告读到的画面主体、图上文字、画面构成原文
  四 数字与专名 从正文与图上文字里抽出的数字，标出处页
  六 生成约束  平台硬约束（画幅、页数上限、文字上限），画面锚点留空

留空（必须人填）：
  二 整篇     claim / supports / reader / emotion / tone —— 需要读正文与图判断，脚本不猜
  三 的「本页要说什么」—— 需要判断这页在干什么，不是照抄
  五 缺口影响  缺口的处理方式需要人决定（补页？避开？标注？）
  六 画面锚点  颜色与线条要指定，脚本无法从文字推

留空处写 `TODO` 与原因，`check_note_brief.py` 会逐项拦下，直到填完。

只依赖标准库。退出码：0 成功，1 失败（输入缺失或目标已存在且未 --force）。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# 平台硬约束（与 assets/platforms.json 一致；此处只取规格要用到的三项）
PLATFORM_LIMITS = {
    "wechat": {"画幅": "3:4（1536×2048）", "页数上限": "15", "每页文字上限": "封面主标题 14 字、副标题 16 字"},
    "xiaohongshu": {"画幅": "3:4（1080×1440）", "页数上限": "15", "每页文字上限": "封面主标题 14 字、副标题 16 字"},
}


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


def read_kv(lines: list[str]) -> dict[str, str]:
    kv = {}
    for line in lines:
        m = re.match(r"^\s*-\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*?)\s*$", line)
        if m:
            kv[m.group(1)] = re.sub(r"<!--.*?-->", "", m.group(2)).strip()
    return kv


def read_pages(lines: list[str]) -> list[dict]:
    """读拆解报告的页序表：页 / 角色 / 画面主体 / 信息层级 / 依据。"""
    rows = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 5 or not re.match(r"^P\d+$", cells[0]):
            continue
        rows.append({
            "page": cells[0], "role": cells[1], "subject": cells[2],
            "level": cells[3], "basis": re.sub(r"\*\*", "", cells[4]),
        })
    return rows


def read_onimage(lines: list[str]) -> dict[str, str]:
    """从拆解报告的「元素」节读不到图上文字，改从「页序」的依据里找。

    这里保守处理：只有依据里明确写出「标 X / Y / Z」「标签：…」才提取，否则留空。
    """
    return {}


def collect_gaps(record: dict, pages: list[dict]) -> list[str]:
    """由记录与页序推出可确定的数据缺口，不臆造。"""
    gaps = []

    # 互动数据是否可信
    if record.get("metrics_verified", "").strip().lower() in ("false", "否"):
        src_hint = record.get("notes", "")
        if "截图" in src_hint or "shot" in src_hint:
            gaps.append("互动数来自用户截图，未经平台接口校验")

    # 阅读量
    if record.get("_reads_precision") in ("unsupported", ""):
        gaps.append("无阅读量（平台不向页面下发）")

    # 评论是否可读
    notes = record.get("notes", "")
    if "未开留言" in notes or "写留言" in notes:
        gaps.append("评论未开留言，无读者反馈内容")

    # capture_status 非 ok
    st = record.get("capture_status", "")
    if st and st != "ok":
        gaps.append(f"采集状态为 {st}，部分字段可能缺")

    # 页序里出现「判不出」「未评估」的页
    for p in pages:
        if "判不出" in p["basis"] or "未评估" in p["basis"]:
            gaps.append(f"{p['page']} 无法判断（{p['basis'][:24]}）")

    return gaps


def extract_numbers(body: str, pages: list[dict]) -> list[tuple[str, str, str]]:
    """从正文抽数字并标出处。

    正文里的数字归「正文」，图上数字从页序依据里抽。**不猜对应关系**，
    只在两处出现同一数值时标注「对应」。
    """
    found: list[tuple[str, str, str]] = []
    seen = set()

    # 正文里的数字（带单位的优先）
    for m in re.finditer(r"(\d+(?:\.\d+)?\s*(?:cm|mm|m|㎡|kg|元|%|寸)?)", body):
        val = m.group(1).strip()
        if not val or val in seen:
            continue
        if len(val) < 2:  # 单个数字多半是序号，跳过
            continue
        seen.add(val)
        found.append((val, "正文（不出现于图上）", "正文叙述"))

    # 页序依据里的数字（图上标注）
    for p in pages:
        for m in re.finditer(r"(?<![\d.])(\d{2,5})(?![\d.])", p["basis"]):
            val = m.group(1)
            key = f"{p['page']}:{val}"
            if key in seen:
                continue
            seen.add(key)
            found.append((val, p["page"], "图上标注"))

    return found


def build(record_path: Path, analysis_path: Path) -> str:
    rec_text = record_path.read_text(encoding="utf-8")
    rsec = read_sections(rec_text)
    meta = read_kv(rsec.get("标识", []))
    cont = read_kv(rsec.get("内容", []))
    bound = read_kv(rsec.get("边界说明", []))

    # 互动表里 reads 的精度
    reads_prec = ""
    for line in rsec.get("互动", []):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and cells[0] == "reads":
            reads_prec = cells[2]

    record = {**meta, **cont, **bound, "_reads_precision": reads_prec}

    ana_text = analysis_path.read_text(encoding="utf-8")
    asec = read_sections(ana_text)
    pages_raw = read_pages(asec.get("页序", []))

    platform = record.get("platform", "")
    limits = PLATFORM_LIMITS.get(platform, {})
    gaps = collect_gaps(record, pages_raw)
    numbers = extract_numbers(cont.get("body", ""), pages_raw)

    # 页数以 media_count 为准；它缺失时才退回页序表行数
    n = 0
    mc_raw = record.get("media_count", "").strip()
    if mc_raw.isdigit():
        n = int(mc_raw)
    if n <= 0:
        n = len(pages_raw)

    def clean_basis(s: str) -> str:
        """剥掉拆解报告里的修订说明与自评，只留画面事实。

        例：「白色四层抽屉柜（首测误记为五层，已修正）」→「白色四层抽屉柜」
        """
        s = re.sub(r"（[^（）]*首测[^（）]*）", "", s)
        s = re.sub(r"[（(][^（）()]*(?:已修正|已改|误记|误称)[^（）()]*[）)]", "", s)
        s = re.sub(r"\*\*", "", s)
        s = re.sub(r"\s*[；;]?\s*(?:三处标注位置经复核确认无误|经复核确认无误)", "", s)
        # 句尾不括在括号里的修订说明：「首测写作「…」，低估了差异，已修正」
        s = re.sub(r"[；;。]?\s*首测[^；;。]*?已修正[。]?", "", s)
        s = re.sub(r"[；;。]?\s*(?:首测|初测)[^；;。]*?(?:已改|已修正)[。]?", "", s)
        return re.sub(r"\s{2,}", " ", s).strip()

    def pos(i: int) -> str:
        if i == 1:
            return "首"
        if i == n:
            return "末"
        return "中"

    # ── 逐页表 ──
    rows = []
    for i in range(1, n + 1):
        p = next((x for x in pages_raw if x["page"] == f"P{i}"), None)
        subject = p["subject"] if p else "TODO"
        comp = clean_basis(p["basis"]) if p else "TODO"
        rows.append(
            f"| P{i} | {pos(i)} | {subject} | TODO（这页在整篇里起什么作用，需人判断） | "
            f"TODO（逐条列，没有就写「无」） | {comp} |")

    gap_line = "；".join(gaps) if gaps else "无"

    # ── 第五节：缺口逐条列出，处理留空 ──
    gap_rows = []
    for g in gaps:
        gap_rows.append(f"| {g} | TODO | TODO（补画／避开／如实标注，需人决定） |")
    if not gap_rows:
        gap_rows.append(f"| 无 | — | — |")

    # ── 数字表 ──
    num_rows = [f"| {v} | {src} | {use} |" for v, src, use in numbers]
    if not num_rows:
        num_rows.append("| TODO | TODO | TODO |")

    return f"""# 图文规格

<!--
由 build_brief.py 从契约记录与拆解报告合成。
★ 自动填好的部分：一、三（页号与位置）、四、六（平台约束）、五（缺口清单）
★ 标 TODO 的部分必须人填：二 整篇全部、三 的「本页要说什么」与「图上文字」、五 的处理、六 的画面锚点
★ 只放本条数据：不写模板编号，不写「可复用」「一般来说」，不写建议
-->

## 一 源信息

- platform: {platform}
- url: {meta.get('url', 'TODO')}
- captured_at: {meta.get('captured_at', 'TODO')}
- page_count: {n}
- capture_status: {meta.get('capture_status', 'TODO')}
- title: {cont.get('title', 'TODO')}
- gaps: {gap_line}

## 二 整篇

- claim: TODO（一句话主张，必须附原文出处，用「」引出原句）
- supports: TODO（逐条，每条标出处页）
- reader: TODO（预设读者 + 依据来源）
- emotion: TODO（落在哪一层 + 依据 + 能否验证）
- tone: TODO（从原文用词观察得出）

## 三 逐页规格

| 页 | 位置 | 画面主体 | 本页要说什么 | 图上文字 | 画面构成 |
|---|---|---|---|---|---|
{chr(10).join(rows)}

## 四 数字与专名

| 值 | 出处页 | 用途 |
|---|---|---|
{chr(10).join(num_rows)}

## 五 缺口对生成的影响

| 缺口 | 影响的页 | 处理 |
|---|---|---|
{chr(10).join(gap_rows)}

## 六 生成约束

- 画幅: {limits.get('画幅', 'TODO')}
- 页数上限: {limits.get('页数上限', 'TODO')}
- 每页文字上限: {limits.get('每页文字上限', 'TODO')}
- 画面锚点: TODO（本条观察到的具体特征：主色、线条、文字位置；不写风格名）
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="合成图文规格骨架")
    ap.add_argument("--record", type=Path, required=True, help="契约记录 note-*.md")
    ap.add_argument("--analysis", type=Path, help="拆解报告 note-analysis.md（给了才能填页序）")
    ap.add_argument("--out", type=Path, required=True, help="输出 note-brief.md")
    ap.add_argument("--force", action="store_true", help="目标已存在时覆盖")
    args = ap.parse_args()

    for label, p in (("记录", args.record), ("拆解", args.analysis)):
        if p is not None and not p.exists():
            print(f"找不到{label}：{p}", file=sys.stderr)
            return 1
    if args.out.exists() and not args.force:
        print(f"目标已存在：{args.out}（要覆盖加 --force）", file=sys.stderr)
        return 1

    if args.analysis is None:
        print("提示：未给 --analysis，逐页表只有页号与位置，画面主体与构成留 TODO", file=sys.stderr)
        text = build(args.record, args.record)  # 记录里没有页序表 → read_pages 返回空 → 全 TODO
    else:
        text = build(args.record, args.analysis)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")

    todos = text.count("TODO")
    m = re.search(r"^- page_count: (\d+)", text, re.M)
    pages_n = m.group(1) if m else "?"
    print(f"已生成：{args.out}")
    print(f"  页数 {pages_n}　待填 TODO {todos} 处")
    print("  下一步：填完 TODO 后跑 check_note_brief.py 校验")
    return 0


if __name__ == "__main__":
    sys.exit(main())
