#!/usr/bin/env python3
"""结构拆解检查：拆解深度、页序完整性、角色白名单、依据是否真写了「看到了什么」。

    python3 check_note_analysis.py <项目>/note-analysis.md --record <项目>/inputs/note-*.md
    python3 check_note_analysis.py <项目>/note-analysis.md --record ... --json

要对着契约记录一起查——拆解深度由 `media_count` 决定，单独看分析文件无法判断深度有没有标错。

查七类：
  0. 爆款判定闸门：缺「爆款判定」一节 / 结论不在白名单 / 判定为 not_viral 或
     undecided 却输出了页序或骨架（viral-detection.md §四、§八）
  1. 深度与记录矛盾：media_count ≥ 2 却标 B / C；media_count = 1 却标 A
  2. 深度 B 时出现页序表：仅封面不该有页序
  3. 角色不在 content-templates.md 第六节的白名单
  4. 依据为空，或只有尺寸/文件名而没有「看到什么」
  5. 页序行数与 media_count 不符（深度 A）
  6. 骨架为空、重组页数与参照页数偏差超过 ±1 且没写理由

闸门关闭（not_viral / undecided）时，第 2～6 类与信息价值六问不再要求——
那些内容本应留空。判定链本身由 check_viral.py 计算，本脚本只核对结论与拆解是否自相矛盾。

不读图片、不判断内容好坏、不替代人工看图。只依赖标准库。退出码：有 error 为 1。

# >>> TRACE-BEGIN
开发期排查加 ``--trace`` 或设 ``IMAGE_PASSAGE_DEBUG=1``，会把两份输入副本、
深度判定、页序解析、可信度扫描与最终报告写到 ``_trace/`` 下。默认关闭时零副作用。
# <<< TRACE-END
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# >>> TRACE-BEGIN
try:
    from _trace import NullTrace, make_trace
except ImportError:  # 发布版不含 _trace.py
    NullTrace = None  # type: ignore[assignment]
    make_trace = None  # type: ignore[assignment]

_TRACE = None  # 由 main() 设置；未开启时 _tr() 返回空操作对象


def _tr():
    """当前追踪器。发布版里这段整体被 strip_debug.py 移除，调用点也不会保留。"""
    return _TRACE if _TRACE is not None else NullTrace()
# <<< TRACE-END

# 与 content-templates.md 第六节一致
ROLES = {
    "封面 P1": ("封面", "p1", "cover"),
    "起始内页": ("起始", "开头"),
    "中间页": ("中间",),
    "目录页": ("目录",),
    "收束页": ("收束", "收尾", "结尾"),
}
ROLE_FLAT = list(ROLES) + [a for v in ROLES.values() for a in v]

# 信息价值六问：三项是关键（拆不出即判分析价值不足），三项受数据限制可不可得
Q_CRITICAL = {"内容结构", "核心观点", "可复用方法"}
EV_MARKS = ("【实证】", "【推断】", "【不可得】", "实证", "推断", "不可得")

# 爆款判定闸门（viral-detection.md §四）：结论不在前两个里就不许拆
VIRAL_VERDICTS = ("viral", "not_viral", "undecided", "forced")
VIRAL_OPEN = ("viral", "forced")          # 闸门放行
VIRAL_CLOSED = ("not_viral", "undecided")  # 闸门关闭
CONFIDENCE_MARKS = ("high", "medium", "low", "高", "中", "低")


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


def strip_md(s: str) -> str:
    """去掉 Markdown 的强调与行内代码标记，避免 `**A**` 被读成 `*A*`。"""
    s = re.sub(r"\*\*|__|`", "", s)
    s = re.sub(r"<!--.*?-->", "", s)
    return s.strip()


def read_kv(lines: list[str]) -> dict[str, str]:
    kv: dict[str, str] = {}
    for line in lines:
        m = re.match(r"^\s*-\s*([A-Za-z_][A-Za-z0-9_]*|\S+)\s*:\s*(.*?)\s*$", line)
        if m:
            kv[m.group(1)] = strip_md(m.group(2))
    return kv


def read_pages(lines: list[str]) -> list[list[str]]:
    rows = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 4:
            continue
        if cells[0] in ("页", "") or set(cells[0]) <= set("-: "):
            continue
        if re.match(r"^P\d+$", cells[0]):
            rows.append(cells)
    return rows


def get_media_count(record: Path) -> int | None:
    m = re.search(r"^-\s*media_count:\s*(\d+)", record.read_text(encoding="utf-8"), re.M)
    return int(m.group(1)) if m else None


def read_metrics(record: Path) -> dict[str, dict[str, str]]:
    """读契约记录的互动表，返回 {指标: {value, precision, source}}。"""
    text = record.read_text(encoding="utf-8")
    m = re.search(r"^## 互动\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        return {}
    out: dict[str, dict[str, str]] = {}
    for line in m.group(1).splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 4 or cells[0] in ("metric", "") or set(cells[0]) <= set("-: "):
            continue
        out[cells[0]] = {"value": cells[1], "precision": cells[2], "source": cells[3]}
    return out


def get_boundary(record: Path) -> dict[str, str]:
    """读「边界说明」小节，返回 {字段: 值}。"""
    text = record.read_text(encoding="utf-8")
    m = re.search(r"^## 边界说明\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        return {}
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        mm = re.match(r"^\s*-\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*?)\s*$", line)
        if mm:
            out[mm.group(1)] = re.sub(r"<!--.*?-->", "", mm.group(2)).strip()
    return out


def read_viral(secs: dict[str, list[str]]) -> dict:
    """读「爆款判定」小节。字段与 viral-detection.md §七 一致。"""
    lines = secs.get("爆款判定")
    if lines is None:
        return {"missing": True, "verdict": "", "channel": "", "metrics": "",
                "threshold": "", "confidence": "", "basis": "", "gap": "", "forced": ""}
    kv = read_kv(lines)
    return {
        "missing": False,
        "verdict": kv.get("判定结论", "").lower(),
        "channel": kv.get("判定通道", ""),
        "metrics": kv.get("使用指标", ""),
        "threshold": kv.get("阈值与来源", ""),
        "confidence": kv.get("数据可信度", "").lower(),
        "basis": kv.get("判定依据", ""),
        "gap": kv.get("不拆解原因", ""),
        "forced": kv.get("强制拆解", ""),
    }


def check_provenance(analysis: Path, record: Path, viral_ok: bool = False) -> list[dict]:
    """单记录可信度检查：分析里若引用了互动数，必须与记录的来源口径一致。

    ``viral_ok``：已过爆款判定闸门时，引用互动数判断热度是被授权的，
    不再报 ``heat-from-metric``——判定链本身就是规则允许的判断入口。
    缺标注、把约数当精确值这两条始终生效。
    """
    issues: list[dict] = []
    text = analysis.read_text(encoding="utf-8")
    metrics = read_metrics(record)
    bound = get_boundary(record)

    unverified = [
        k for k, v in metrics.items()
        if v["source"] in ("shot", "user") and v["value"]
    ]
    # 约数同样是「不能当精确值用」的一类：来源可以是 page，但值是下限
    approx = [
        k for k, v in metrics.items()
        if v.get("precision") == "approx" and v.get("value")
    ]
    verified_flag = bound.get("metrics_verified", "").strip().lower() in ("true", "是")

    # 判热度：没有「爆款判定」一节时，任何指标都不许用来判热度——包括接口精确值。
    # 判定链才是被授权的入口，值精确不等于判定合规。
    if not viral_ok:
        for name, entry in metrics.items():
            val = entry.get("value", "")
            if not val:
                continue
            pat = rf"(?:{name}|点赞|收藏|评论|分享|转发|赞)\s*[:：=]?\s*{re.escape(val)}(?!\d)"
            hit = None
            for m in re.finditer(pat, text):
                ctx = text[max(0, m.start() - 120): m.end() + 120]
                if re.search(r"爆款|热门|高于同类|碾压|排序|排名|最强|数据很好|表现优异", ctx):
                    hit = m
                    break
            if hit:
                issues.append({
                    "level": "error", "code": "heat-from-metric",
                    "field": "互动",
                    "detail": (f"分析里用 {name} = {val} 判断热度，但全文没有「爆款判定」一节；"
                               "判热度须按 viral-detection.md 的判定链走，"
                               "先跑 check_viral.py 并把结论写进 note-analysis.md 的「爆款判定」")
                })
                break

    if not unverified and not approx:
        return issues

    # 分析正文里是否出现了具体互动数字
    nums = {k: metrics[k]["value"] for k in set(unverified) | set(approx)}
    for name, val in nums.items():
        # 形如「点赞 8」「收藏 2」「likes = 8」「赞 8 个」
        pat = rf"(?:{name}|点赞|收藏|评论|分享|转发|赞)\s*[:：=]?\s*{re.escape(val)}(?!\d)"
        for m in re.finditer(pat, text):
            ctx = text[max(0, m.start() - 120): m.end() + 120]
            if name in unverified and not re.search(
                    r"未经.{0,4}校验|截图|仅参考|metrics_verified|可信度|来源", ctx):
                issues.append({
                    "level": "error", "code": "unverified-metric-cited",
                    "field": "互动",
                    "detail": (f"分析里引用了 {name} = {val}，但该值来自 {metrics[name]['source']}，"
                               "未经平台接口校验；引用时必须在同一句里标注「未经校验」或「来自截图」")
                })
            # 约数被当成精确整数引用
            if name in approx and not re.search(r"约|approx|下限|≈|不足|左右", ctx):
                issues.append({
                    "level": "error", "code": "approx-cited-as-exact",
                    "field": "互动",
                    "detail": (f"分析里引用了 {name} = {val}，但记录标的是 approx（原始显示为约数，"
                               f"{val} 只是下限）；必须写成「约 {val}」或标「approx」，不能当精确值用")
                })
            break

    if (unverified or approx) and not verified_flag:
        parts = []
        if unverified:
            tags = "/".join(sorted({metrics[k]["source"] for k in unverified}))
            parts.append(f"{len(unverified)} 个未校验互动数（来源 {tags}）")
        if approx:
            parts.append(f"{len(approx)} 个约数（approx）")
        issues.append({
            "level": "warning", "code": "unverified-source-present",
            "field": "metrics_verified",
            "detail": (f"记录含 {'、'.join(parts)}；"
                       "分析产出不得据此排序或判断热度")
        })
    return issues


def check_cross_summary(records: list[Path]) -> list[dict]:
    """多记录汇总检查：混入未校验数据时禁止排序比较（note-analysis.md §七）。"""
    issues: list[dict] = []
    if len(records) < 2:
        return issues

    rows = []
    for r in records:
        m = read_metrics(r)
        b = get_boundary(r)
        plat = re.search(r"^-\s*platform:\s*(\S+)", r.read_text(encoding="utf-8"), re.M)
        rows.append({
            "file": r.name,
            "platform": plat.group(1) if plat else "?",
            "verified": b.get("metrics_verified", "").strip().lower() in ("true", "是"),
            "likes": (m.get("likes") or {}).get("value", ""),
            "likes_src": (m.get("likes") or {}).get("source", ""),
        })

    mixed_ver = {r["verified"] for r in rows}
    if len(mixed_ver) > 1:
        bad = [r["file"] for r in rows if not r["verified"]]
        issues.append({
            "level": "error", "code": "mixed-verification",
            "field": "跨记录汇总",
            "detail": (f"这批记录里既有经接口校验的、也有未经校验的（{', '.join(bad)}）；"
                       "不得把互动数并排比较或合并计算，应分组报告并各自标注来源")
        })

    mixed_plat = {r["platform"] for r in rows}
    if len(mixed_plat) > 1:
        issues.append({
            "level": "warning", "code": "cross-platform-metrics",
            "field": "跨记录汇总",
            "detail": (f"这批记录跨平台（{'/'.join(sorted(mixed_plat))}）；"
                       "两平台互动数的取数方式与精度不同，只能比结构，不能比数值大小")
        })

    unver = [r for r in rows if not r["verified"] and r["likes"]]
    if len(unver) >= 2:
        issues.append({
            "level": "error", "code": "rank-unverified",
            "field": "跨记录汇总",
            "detail": (f"有 {len(unver)} 条未校验互动数（{', '.join(r['file'] for r in unver)}），"
                       "不得按点赞数排优先级——微信侧数据来自截图且无阅读量，无从归一化")
        })
    return issues


def read_value_section(secs: dict[str, list[str]]) -> dict:
    """读「信息价值」六问表与判定。

    表格式：| # | 问题 | 结论 | 证据 |，六行分别对应内容结构/核心观点/受众需求/
    情绪触发点/传播机制/可复用方法。
    """
    lines = secs.get("信息价值")
    if lines is None:
        return {"missing": True, "rows": [], "verdict": "", "verdict_reason": ""}

    rows = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [strip_md(c) for c in s.strip("|").split("|")]
        if len(cells) < 4:
            continue
        if cells[0] in ("#", "") or set(cells[0]) <= set("-: "):
            continue
        rows.append((cells[0], cells[1], cells[2], cells[3]))

    # 判定与理由
    verdict = ""
    reason = ""
    in_verdict = False
    for line in lines:
        if line.strip().startswith("### 判定"):
            in_verdict = True
            continue
        if in_verdict:
            if line.strip().startswith("###") or line.strip().startswith("## "):
                in_verdict = False
                continue
            m = re.match(r"^\s*-\s*分析价值\s*:\s*(.*)$", line)
            if m:
                verdict = strip_md(m.group(1))
            m2 = re.match(r"^\s*-\s*(不足的项与原因|不足原因)\s*:\s*(.*)$", line)
            if m2:
                reason = strip_md(m2.group(2))

    return {"missing": False, "rows": rows, "verdict": verdict, "verdict_reason": reason}


def check(analysis: Path, record: Path) -> dict:
    text = analysis.read_text(encoding="utf-8")
    secs = read_sections(text)
    issues: list[dict] = []

    def err(code, field, detail):
        issues.append({"level": "error", "code": code, "field": field, "detail": detail})

    def warn(code, field, detail):
        issues.append({"level": "warning", "code": code, "field": field, "detail": detail})

    head = read_kv(secs.get("输入", []))
    depth = strip_md(head.get("拆解深度", "")).upper()[:1]
    mc = get_media_count(record)

    # >>> TRACE-BEGIN
    _tr().snapshot(analysis, "analysis")
    _tr().snapshot(record, "record")
    _tr().step("depth-decision", {
        "sections": sorted(secs.keys()),
        "输入小节": head,
        "拆解深度原文": head.get("拆解深度", ""),
        "解析后深度": depth,
        "record_media_count": mc,
    })
    # <<< TRACE-END

    # ── 1. 深度与记录矛盾 ──
    if not depth:
        err("missing-depth", "拆解深度", "必填：拆解深度为空，应为 A / B / C")
    elif depth not in ("A", "B", "C"):
        err("bad-depth", "拆解深度", f"拆解深度「{depth}」只能是 A / B / C")
    elif mc is not None:
        if mc >= 2 and depth in ("B", "C"):
            err("depth-conflict", "拆解深度",
                f"记录 media_count = {mc}（有 {mc} 张内页），却标深度 {depth}；应为 A")
        if mc == 1 and depth == "A":
            err("depth-conflict", "拆解深度",
                "记录 media_count = 1（仅封面），却标深度 A；应标 B 并留空页序")
        if mc == 0 and depth != "C":
            warn("depth-suspect", "拆解深度", f"记录 media_count = 0，深度可能要标 C")

    pages = read_pages(secs.get("页序", []))

    # >>> TRACE-BEGIN
    _tr().step("pages-parsed", {
        "row_count": len(pages),
        "rows": [{"page": r[0], "role": r[1] if len(r) > 1 else "",
                  "subject": r[2] if len(r) > 2 else "",
                  "level": r[3] if len(r) > 3 else "",
                  "basis": r[4] if len(r) > 4 else ""} for r in pages],
    })
    # <<< TRACE-END

    # ── 0. 爆款判定闸门（viral-detection.md §四、§八）──
    viral = read_viral(secs)
    verdict = viral["verdict"]
    gate_closed = verdict in VIRAL_CLOSED
    gate_open = (not viral["missing"]) and verdict in VIRAL_OPEN

    if viral["missing"]:
        err("no-viral-verdict", "爆款判定",
            "缺少「爆款判定」一节。拆解前必须先判爆款（references/viral-detection.md）；"
            "跑 scripts/check_viral.py --target <记录> --md 生成后粘在最前面")
    else:
        if not verdict:
            err("bad-viral-verdict", "判定结论", "判定结论为空，应为 viral / not_viral / undecided / forced")
        elif verdict not in VIRAL_VERDICTS:
            err("bad-viral-verdict", "判定结论",
                f"判定结论「{verdict}」不在白名单（viral / not_viral / undecided / forced）")
        if not viral["channel"]:
            err("no-viral-channel", "判定通道", "未写判定通道；应写 T1～T4 中的一条")
        if not viral["basis"]:
            err("no-viral-basis", "判定依据",
                "判定依据为空；须写明用了哪些指标、与什么阈值比、结果如何，结论才可复核")
        if not viral["metrics"]:
            warn("no-viral-metrics", "使用指标", "未写使用的指标，判定结论无法复核")
        if not viral["confidence"]:
            warn("no-viral-confidence", "数据可信度", "未写数据可信度（high / medium / low）")
        elif not any(m in viral["confidence"] for m in CONFIDENCE_MARKS):
            err("bad-viral-confidence", "数据可信度",
                f"可信度「{viral['confidence']}」不合法，应为 high / medium / low")
        if gate_closed and not viral["gap"]:
            err("no-verdict-reason", "不拆解原因",
                f"判定为 {verdict} 时必须写明不拆解的原因；写清是 U1～U6 中的哪一种")
        if verdict == "forced" and not re.search(r"是|yes|true", viral["forced"], re.I):
            err("forced-not-marked", "强制拆解",
                "判定为 forced 时「强制拆解」必须写「是」，并引用户原话")
        # 判为 viral 却标「强制拆解」才是矛盾——那等于把算得出的依据说成用户特批。
        # 只查 viral：forced 本身就必须标「是」（上一条检查要求），不能一并拦。
        if verdict == "viral" and re.search(r"^是", viral["forced"].strip()):
            err("verdict-forced-conflict", "强制拆解",
                f"判定结论为 {verdict} 却标了强制拆解；两者只能择一")

        if gate_closed:
            if pages:
                err("decomposed-without-viral", "页序",
                    f"判定结论为 {verdict}，闸门关闭，不得输出页序；当前表里有 {len(pages)} 行")
            skel_raw = secs.get("骨架", [])
            if [l for l in skel_raw if re.match(r"^\s*P\d+", l)]:
                err("decomposed-without-viral", "骨架",
                    f"判定结论为 {verdict}，闸门关闭，不得输出骨架")
            elif skel_raw and not any("未拆解" in l for l in skel_raw):
                warn("no-gate-note", "骨架",
                     f"判定为 {verdict} 时骨架应写「未拆解：判定结论为 {verdict}，原因见上」")

    # >>> TRACE-BEGIN
    _tr().step("viral-gate", {"verdict": verdict, "gate_closed": gate_closed,
                              "fields": viral})
    # <<< TRACE-END

    # ── 2. 深度 B/C 不该有页序 ──
    if depth in ("B", "C") and pages:
        err("pages-with-shallow-depth", "页序",
            f"深度 {depth} 不应输出页序，但表里有 {len(pages)} 行；B/C 的页序应留空并写理由")

    # ── 3~5. 页序逐行（闸门关闭时不查：页序本应留空）──
    if depth == "A" and not gate_closed:
        if not pages:
            err("no-pages", "页序", "深度 A 必须有页序表")
        elif mc is not None and len(pages) != mc:
            err("page-count-mismatch", "页序",
                f"页序 {len(pages)} 行，记录 media_count = {mc}")
        # 页码必须从 P1 起连续，不能跳号或改名
        seq = []
        for cells in pages:
            m = re.match(r"^P(\d+)$", cells[0])
            if m:
                seq.append(int(m.group(1)))
        if seq and seq != list(range(1, len(seq) + 1)):
            err("page-seq-gap", "页序",
                f"页码应为 P1..P{len(seq)} 连续，实际 {['P'+str(i) for i in seq]}")
        for cells in pages:
            page, role, subject, level, basis = [strip_md(c) for c in (cells + [""] * 5)[:5]]
            if not role:
                if "判不出" not in basis and "未评估" not in basis:
                    err("role-empty", page,
                        f"{page} 角色为空，且依据里没写「判不出」或「未评估」")
            elif not any(role.startswith(k) or k in role for k in ROLE_FLAT):
                err("role-unknown", page,
                    f"{page} 角色「{role}」不在 content-templates.md 第六节的五个角色里")
            if not basis:
                err("basis-empty", page, f"{page} 依据为空；看不到就写「判不出（原因）」")
            else:
                # 依据只有尺寸/数字/文件名，没有描述性文字
                stripped = re.sub(r"[\d\s×xX*,，.。:：|（）()\-—]", "", basis)
                if len(stripped) < 6:
                    err("basis-from-size", page,
                        f"{page} 依据「{basis}」几乎只有数字或尺寸，不能用来推断画面内容")
                if re.search(r"\.(jpg|png|jpeg|webp)\b", basis, re.I) and len(stripped) < 12:
                    err("basis-from-filename", page,
                        f"{page} 依据靠文件名推断画面内容")

    # ── 6. 骨架与页数对齐（闸门关闭时不查：骨架本应留空）──
    skel_lines = [l for l in secs.get("骨架", []) if re.match(r"^\s*P\d+", l)]
    if not gate_closed:
        if not skel_lines:
            if not any("```" in l for l in secs.get("骨架", [])):
                err("no-skeleton", "骨架", "骨架为空")

    reorg = read_kv(secs.get("重组方案", []))
    align = strip_md(reorg.get("页数对齐", ""))
    if align and not gate_closed:
        m = re.search(r"参照\s*(\d+)\s*页.*?本次\s*(\d+)\s*页", align)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if abs(a - b) > 1 and "理由" not in align and "因" not in align:
                err("align-over-tolerance", "页数对齐",
                    f"参照 {a} 页、本次 {b} 页，偏差 {abs(a-b)} 超过 ±1，但没写理由")
        else:
            warn("align-unparsable", "页数对齐",
                 f"页数对齐「{align}」读不出「参照 N 页 / 本次 M 页」，无法核对偏差")

    # ── 7. 可信度：引用未校验互动数必须随行标注 ──
    # 已过判定闸门（有合法的「爆款判定」一节）时，引用互动数判热度是被授权的
    viral_ok = (not viral["missing"]) and verdict in VIRAL_VERDICTS
    prov = check_provenance(analysis, record, viral_ok=viral_ok)
    issues.extend(prov)

    # ── 8. 信息价值六问与证据等级（note-analysis.md §七之二）──
    # 闸门关闭时不解拆，本节本应不存在，不作要求
    q = read_value_section(secs)
    if gate_closed:
        pass
    elif q["missing"]:
        warn("no-value-section", "信息价值",
             "缺少「信息价值」一节。拆解不能只用「这是爆款」下结论，须逐项回答"
             "内容结构/核心观点/受众需求/情绪触发点/传播机制/可复用方法，并标证据等级")
    else:
        for no, question, answer, ev in q["rows"]:
            if not answer:
                if question in Q_CRITICAL:
                    err("value-unanswered", f"信息价值 {no}",
                        f"「{question}」是关键项（内容结构/核心观点/可复用方法），必须给结论；"
                        "拆不出就写「无法拆出」并说明卡在哪")
                else:
                    warn("value-unanswered", f"信息价值 {no}",
                         f"「{question}」未填；受数据限制可写「不可得」并说明缺什么")
                continue
            if not any(m in ev for m in EV_MARKS):
                err("value-no-evidence", f"信息价值 {no}",
                    f"「{question}」的结论没标证据等级，须注明【实证】/【推断】/【不可得】；"
                    "推断要写依据，不可得要写缺什么")
            if "不可得" in answer and not re.search(r"缺|无|没有|未|不提供", ev):
                warn("undecidable-no-reason", f"信息价值 {no}",
                     f"「{question}」标为不可得，但证据栏没说明缺什么")
            # 用外部常识套用替代本材料得出的结论
            if re.search(r"一般来说|通常|一般而言|大多(数)?情况下|这类内容(都|一般)", answer + ev):
                warn("value-generic-claim", f"信息价值 {no}",
                     f"「{question}」用了「一般来说／通常」这类套用，"
                     "不等于从本材料得出的结论；要么改用材料中的证据，要么直接写「不可得」")
        if not q["verdict"]:
            err("value-no-verdict", "信息价值", "缺少「分析价值」判定（充分 / 部分 / 不足）")
        elif "不足" in q["verdict"] and not q["verdict_reason"]:
            err("value-verdict-no-reason", "信息价值",
                "判定为「不足」时必须写明不足的项与原因")

    # >>> TRACE-BEGIN
    _tr().step("provenance-scan", {
        "record_metrics": read_metrics(record),
        "record_boundary": get_boundary(record),
        "issues_from_provenance": prov,
    })
    _tr().step("issues", {"count": len(issues), "items": issues})
    # <<< TRACE-END

    return {
        "file": str(analysis),
        "record": str(record),
        "viral": verdict,
        "gate": "open" if gate_open else "closed",
        "depth": depth,
        "media_count": mc,
        "pages": len(pages),
        "issues": issues,
        "errors": sum(1 for i in issues if i["level"] == "error"),
        "warnings": sum(1 for i in issues if i["level"] == "warning"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="结构拆解检查")
    ap.add_argument("analysis", type=Path, nargs="?", help="note-analysis.md")
    ap.add_argument("--record", type=Path, action="append", default=[],
                    help="对应的 note-*.md；可重复给多个，用于跨记录汇总检查")
    ap.add_argument("--json", action="store_true")
    # >>> TRACE-BEGIN
    ap.add_argument("--trace", action="store_true",
                    help="开发期：把两份输入、中间态与报告写入 _trace/（也可设 IMAGE_PASSAGE_DEBUG=1）")
    # <<< TRACE-END
    args = ap.parse_args()

    # >>> TRACE-BEGIN
    global _TRACE
    _TRACE = make_trace(
        "analysis",
        (args.analysis.name if args.analysis else f"cross-{len(args.record)}"),
        args.trace,
    )
    # <<< TRACE-END

    # 汇总模式：--record 给多个时不要求 analysis
    if len(args.record) >= 2 and args.analysis is None:
        for p in args.record:
            if not p.exists():
                print(f"找不到文件：{p}", file=sys.stderr)
                return 1
        # >>> TRACE-BEGIN
        for p in args.record:
            _TRACE.snapshot(p, p.stem)
        # <<< TRACE-END
        issues = check_cross_summary(args.record)
        # >>> TRACE-BEGIN
        _TRACE.step("cross-summary", {
            "records": [str(p) for p in args.record],
            "per_record": [{"file": p.name,
                            "metrics": read_metrics(p),
                            "boundary": get_boundary(p)} for p in args.record],
            "issues": issues,
        })
        # <<< TRACE-END
        if args.json:
            print(json.dumps({"mode": "cross", "records": len(args.record),
                              "issues": issues,
                              "errors": sum(1 for i in issues if i["level"] == "error"),
                              "warnings": sum(1 for i in issues if i["level"] == "warning")},
                             ensure_ascii=False, indent=2))
        else:
            print(f"跨记录汇总：{len(args.record)} 条")
            if not issues:
                print("  没有发现问题。")
            for it in issues:
                tag = "错误" if it["level"] == "error" else "提醒"
                print(f"  [{tag}] {it['field']}：{it['detail']}")
            e = sum(1 for i in issues if i["level"] == "error")
            w = sum(1 for i in issues if i["level"] == "warning")
            print(f"  错误 {e}，提醒 {w}")
        # >>> TRACE-BEGIN
        _TRACE.finish({"mode": "cross", "records": len(args.record), "issues": issues})
        # <<< TRACE-END
        return 1 if any(i["level"] == "error" for i in issues) else 0

    if args.analysis is None or not args.record:
        ap.error("需要 analysis 路径和一个 --record；或只给两个以上 --record 走汇总模式")

    record = args.record[0]
    for p in (args.analysis, record):
        if not p.exists():
            print(f"找不到文件：{p}", file=sys.stderr)
            return 1

    r = check(args.analysis, record)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print(f"文件：{r['file']}")
        print(f"  爆款判定：{r['viral'] or '未判'}"
              f"　闸门：{'放行' if r['gate'] == 'open' else '关闭'}")
        print(f"  深度：{r['depth'] or '—'}　记录 media_count：{r['media_count']}　页序：{r['pages']} 行")
        if not r["issues"]:
            print("  没有发现问题。")
        for it in r["issues"]:
            tag = "错误" if it["level"] == "error" else "提醒"
            print(f"  [{tag}] {it['field']}：{it['detail']}")
        print(f"  错误 {r['errors']}，提醒 {r['warnings']}")
    # >>> TRACE-BEGIN
    _TRACE.finish(r)
    # <<< TRACE-END
    return 1 if r["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
