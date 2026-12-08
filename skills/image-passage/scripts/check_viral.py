#!/usr/bin/env python3
"""爆款判定：按判定链 T1→T4 判定一条笔记是否为爆款，并给出拆解闸门结论。

    python3 check_viral.py --target <项目>/inputs/note-A.md
    python3 check_viral.py --target <项目>/inputs/note-A.md --batch <项目>/inputs/note-*.md
    python3 check_viral.py --target <项目>/inputs/note-A.md --force
    python3 check_viral.py --target <项目>/inputs/note-A.md --md     # 输出可直接粘进 note-analysis.md 的小节

判定链：T1 浏览量 → T2 CES 绝对量 → T3 同批相对 → T4 不可判定。
判据见 references/viral-detection.md，公式、权重与阈值见 assets/viral-thresholds.json。

CES = 赞×1 + 藏×1 + 评×4 + 转×4
    「关注×8」已剔除：两平台都不下发单篇关注数，属平台不提供（unsupported），
    该项在方程中不成立。剔除而非置零，输出里会写明。

本脚本不发起请求、不读图片、不改任何文件，只读契约记录与阈值表。

退出码：判定为 viral / forced 时为 0；not_viral / undecided 时为 1（表示闸门关闭，不得进入拆解）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
THRESHOLD_FILE = SKILL_DIR / "assets" / "viral-thresholds.json"

INTERACTION_KEYS = ("likes", "collects", "comments", "shares")
REQUIRED_THRESHOLD_FIELDS = ("basis", "source", "verified_on", "confidence")
VERDICTS = ("viral", "not_viral", "undecided", "forced")
DATA_RANK = {"low": 0, "medium": 1, "high": 2}


# ─────────────────────────── 记录解析 ───────────────────────────

def read_section(text: str, name: str) -> str:
    m = re.search(rf"^##\s*{name}\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def read_metrics(text: str) -> dict[str, dict[str, str]]:
    """读「互动」表，返回 {指标: {value, precision, source}}。"""
    out: dict[str, dict[str, str]] = {}
    for line in read_section(text, "互动").splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 4 or cells[0] in ("metric", "") or set(cells[0]) <= set("-: "):
            continue
        out[cells[0]] = {"value": cells[1], "precision": cells[2], "source": cells[3]}
    return out


def read_identity(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in read_section(text, "标识").splitlines():
        m = re.match(r"^\s*-\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*?)\s*$", line)
        if m:
            out[m.group(1)] = re.sub(r"<!--.*?-->", "", m.group(2)).strip()
    return out


def read_boundary(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in read_section(text, "边界说明").splitlines():
        m = re.match(r"^\s*-\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*?)\s*$", line)
        if m:
            out[m.group(1)] = re.sub(r"<!--.*?-->", "", m.group(2)).strip()
    return out


def parse_num(raw: str) -> float | None:
    """把记录里的值转成数字。兼容未归一化的 24.8K / 1.2万 / 10万+。

    `+` 是平台自己给的下限刻度（微信「阅读 10万+」）。它既可能跟在单位后面
    （`10万+`、`1.2w+`），也可能直接跟数字（`10+`），而单位判断只看末尾——
    不先把 `+` 剥掉，`endswith("万")` 两个分支都不命中，落到纯数字正则上必失败。

    注意：剥掉 `+` 只去掉符号，**不改变「这是下限」这件事**。精度由记录里的
    `precision` 字段负责（`10万+` 记 `approx`，`t1_reads` 会据此在结论里补
    「该刻度是下限」），本函数只回数字，不承担精度判断。
    """
    s = (raw or "").strip().replace(",", "").replace("，", "")
    s = s.rstrip("+＋").strip()
    if not s:
        return None
    mult = 1.0
    if s.endswith(("K", "k")):
        mult, s = 1000.0, s[:-1]
    elif s.endswith(("W", "w", "万")):
        mult, s = 10000.0, s[:-1]
    m = re.match(r"^(\d+(?:\.\d+)?)$", s)
    if not m:
        return None
    return float(m.group(1)) * mult


def is_numeric(entry: dict[str, str] | None) -> bool:
    if not entry:
        return False
    return entry.get("precision") in ("exact", "approx") and parse_num(entry.get("value", "")) is not None


def load_record(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    ident = read_identity(text)
    bound = read_boundary(text)
    verified = bound.get("metrics_verified", "").strip().lower() in ("true", "是")
    return {
        "path": path,
        "name": path.name,
        "platform": ident.get("platform", ""),
        "collector": ident.get("collector", ""),
        "keyword": ident.get("keyword", ""),
        "metrics": read_metrics(text),
        "metrics_verified": verified,
        "boundary": bound,
    }


# ─────────────────────────── 阈值解析 ───────────────────────────

def load_thresholds(warnings: list[str]) -> dict:
    if not THRESHOLD_FILE.exists():
        warnings.append(f"阈值表不存在：{THRESHOLD_FILE}，所有阈值通道都不可算")
        return {}
    try:
        return json.loads(THRESHOLD_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        warnings.append(f"阈值表不是合法 JSON（{exc}）；所有阈值通道都不可算")
        return {}


def pick_entry(th: dict, platform: str, key: str) -> tuple[dict | None, str]:
    """取阈值条目：平台块优先，回退到顶层共用条目。返回 (条目, 位置标签)。"""
    plat = th.get(platform) or {}
    if isinstance(plat.get(key), dict):
        return plat[key], f"{platform}.{key}"
    if isinstance(th.get(key), dict):
        return th[key], f"{key}（跨平台共用）"
    return None, f"{platform}.{key}"


def usable(entry: dict | None, warnings: list[str], where: str) -> bool:
    """阈值条目是否可用：四项元数据齐全且 threshold 非 null。"""
    if not entry:
        return False
    if entry.get("threshold") is None:
        warnings.append(f"{where}：threshold 为 null（尚无可用阈值），该通道跳过")
        return False
    missing = [f for f in REQUIRED_THRESHOLD_FIELDS if not str(entry.get(f, "")).strip()]
    if missing:
        warnings.append(f"{where}：缺少 {'/'.join(missing)}，该阈值不生效（不猜、不补默认值）")
        return False
    return True


# ─────────────────────────── 可信度 ───────────────────────────

def data_confidence(rec: dict, keys: tuple[str, ...]) -> str:
    if not rec["metrics_verified"]:
        return "low"
    used = [rec["metrics"].get(k, {}) for k in keys]
    if any(e.get("source") in ("shot", "user") for e in used if e):
        return "low"
    if any(e.get("precision") == "approx" for e in used if e):
        return "medium"
    return "high"


def threshold_confidence(entry: dict | None) -> str:
    if not entry:
        return "low"
    return "high" if entry.get("basis") == "platform-display" else "medium"


def combine(a: str, b: str) -> str:
    return a if DATA_RANK[a] <= DATA_RANK[b] else b


# ─────────────────────────── CES ───────────────────────────

def ces_weights(entry: dict) -> dict[str, float]:
    raw = entry.get("weights") or {}
    out = {k: float(v) for k, v in raw.items() if k in INTERACTION_KEYS}
    return out or {"likes": 1.0, "collects": 1.0, "comments": 4.0, "shares": 4.0}


def ces_score(rec: dict, weights: dict[str, float]) -> tuple[float, list[str], list[str]]:
    """按权重求和，返回 (总分, 有值的项, 缺值的项)。"""
    total = 0.0
    have: list[str] = []
    missing: list[str] = []
    for k, w in weights.items():
        e = rec["metrics"].get(k)
        if is_numeric(e):
            total += (parse_num(e["value"]) or 0) * w
            have.append(k)
        else:
            missing.append(k)
    return total, have, missing


def _w(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


def ces_formula(weights: dict[str, float]) -> str:
    return " + ".join(f"{k}×{_w(weights[k])}" for k in INTERACTION_KEYS if k in weights)


def excluded_note(entry: dict) -> str:
    """剔除项的一句话说明。完整理由留在阈值表的 reason 里，输出只给短标签。"""
    ex = entry.get("excluded") or {}
    if not ex:
        return ""
    return "；".join(
        f"{k}×{_w(float(v.get('weight', 0)))} 已剔除（{v.get('label') or '平台不提供'}）"
        for k, v in ex.items())


def threshold_label(entry: dict) -> str:
    """阈值出处的一句话写法。source_label 优先，退回完整 source。"""
    return str(entry.get("source_label") or entry.get("source") or "")


# ─────────────────────────── 判定链 ───────────────────────────

def t1_reads(rec: dict, th: dict, warnings: list[str]) -> dict | None:
    reads = rec["metrics"].get("reads")
    if not is_numeric(reads):
        return None
    entry, where = pick_entry(th, rec["platform"], "reads_display")
    if not usable(entry, warnings, where):
        return None
    val = parse_num(reads["value"]) or 0
    limit = float(entry["threshold"])
    conf = combine(data_confidence(rec, ("reads",)), threshold_confidence(entry))
    hit = val >= limit
    return {
        "channel": "T1",
        "channel_name": "浏览量",
        "verdict": "viral" if hit else "not_viral",
        "metrics_used": f"reads = {reads['value']}（{reads['precision']}）",
        "threshold": f"reads ≥ {int(limit)}（{entry['basis']}，{entry['source']}）",
        "confidence": conf,
        "reason": (f"阅读量 {reads['value']} {'≥' if hit else '<'} 阈值 {int(limit)}"
                   + ("；该刻度是下限，实际可能更高" if reads["precision"] == "approx" else "")),
        "sum_kind": "",
    }


def t2_ces(rec: dict, th: dict, warnings: list[str]) -> dict | None:
    entry, where = pick_entry(th, rec["platform"], "ces")
    if not usable(entry, warnings, where):
        return None
    weights = ces_weights(entry)
    total, have, missing = ces_score(rec, weights)

    if len(have) < 2:
        return None

    limit = float(entry["threshold"])
    # 求和是「确定值」还是「下限」，取决于两件事：有没有缺项，以及有没有约数。
    #
    # 只看缺项是不够的。`approx` 的语义是「≥ 这个数」（页面显示 24.8K 可能是 24,849），
    # 拿四项 approx 求和得到一个数就说它「齐全」、可以判 not_viral，是错的——
    # 真实值可能已经过线。
    #
    # 这条在 2026-12-07 之前不明显，因为小红书还有接口通道给精确整数；
    # 接口停用后小红书的互动数**全是页面值**，这个口子会让每一条小红书笔记
    # 都可能被误判成 not_viral，直接关掉拆解闸门。
    approx_used = [k for k in have if rec["metrics"][k].get("precision") == "approx"]
    if missing:
        sum_kind = "lower_bound"
    elif approx_used:
        sum_kind = "lower_bound"
    else:
        sum_kind = "complete"
    conf = combine(data_confidence(rec, tuple(have)), threshold_confidence(entry))
    ex_note = excluded_note(entry)

    if total >= limit:
        verdict = "viral"
        kind = ""
        if missing:
            tail = f"（缺 {'/'.join(missing)}，实为下限，真实值只会更高）"
        elif approx_used:
            tail = f"（{'/'.join(approx_used)} 为约数，实为下限，真实值只会更高）"
        else:
            tail = "（四项齐全且均为精确值）"
        reason = f"CES {int(total)} ≥ {int(limit)}{tail}"
    elif sum_kind == "lower_bound":
        verdict = "undecided"
        kind = "U3"
        why = (f"缺 {'/'.join(missing)}" if missing
               else f"{'/'.join(approx_used)} 为约数")
        reason = (f"CES {int(total)} 为下限（{why}），"
                  f"未达 {int(limit)}，但无法排除真实值达标")
    else:
        verdict = "not_viral"
        kind = ""
        reason = f"CES {int(total)} < {int(limit)}，四项齐全且均为精确值，可以判定"

    threshold_txt = f"CES ≥ {int(limit)}（{entry['basis']}，{threshold_label(entry)}）"
    if ex_note:
        threshold_txt += f"；{ex_note}"

    res = {
        "channel": "T2",
        "channel_name": "CES 绝对量",
        "verdict": verdict,
        "metrics_used": "，".join(
            f"{k} = {rec['metrics'][k]['value']}（{rec['metrics'][k]['precision']}）×{_w(weights[k])}"
            for k in have) + f"；CES = {int(total)}",
        "threshold": threshold_txt,
        "confidence": conf,
        "reason": reason,
        "sum_kind": sum_kind,
        "formula": ces_formula(weights),
    }
    if kind:
        res["undecided_kind"] = kind
    return res


def t3_relative(rec: dict, batch: list[dict], th: dict, warnings: list[str]) -> dict | None:
    """同批相对判定。只用权重，不需要绝对阈值——阈值没定也能比出高低。"""
    entry, _ = pick_entry(th, rec["platform"], "ces")
    if len(batch) < 5:
        return None

    same = [
        b for b in batch
        if b["platform"] == rec["platform"]
        and b["collector"] == rec["collector"]
        and (not rec["keyword"] or b["keyword"] == rec["keyword"])
        and b["metrics_verified"]
    ]
    if len(same) < 5:
        return None

    weights = ces_weights(entry or {})
    pairs = [(ces_score(b, weights)[0], b) for b in same]
    scores = sorted(s for s, _ in pairs)
    idx = min(len(scores) - 1, int(round(0.8 * (len(scores) - 1))))
    line = scores[idx]
    # 目标自身可能被上面的过滤条件挡在外面（最常见：本条 metrics_verified = false）。
    # 这时比不出相对高低，要降级成「不判定」，不能崩——崩了会让人以为脚本坏了，
    # 而实际含义是「这一条没有可比的同批样本」。
    mine = next((s for s, b in pairs if b["path"] == rec["path"]), None)
    if mine is None:
        warnings.append(
            "同批相对判定跳过了本条：本条不在可比的同批样本里"
            "（metrics_verified 为 false，或平台/通道/关键词与本批其余记录不一致）。"
            "「比不出高低」不等于「不火」。"
        )
        return None
    hit = mine >= line and line > 0
    return {
        "channel": "T3",
        "channel_name": "同批相对",
        "verdict": "viral" if hit else "not_viral",
        "metrics_used": f"本批 {len(same)} 条同平台同通道同关键词，本条的 CES = {int(mine)}",
        "threshold": f"同批 CES 的 P80 = {int(line)}（相对口径，无外部阈值）",
        "confidence": "medium",
        "reason": (f"本条 CES {int(mine)} {'≥' if hit else '<'} 本批 P80 = {int(line)}"
                   f"（{len(same)} 条样本）"),
        "sum_kind": "",
        "formula": ces_formula(weights),
    }


def judge(rec: dict, batch: list[dict], th: dict, force: bool) -> dict:
    warnings: list[str] = []

    if force:
        return {
            "verdict": "forced",
            "channel": "—",
            "channel_name": "用户强制",
            "metrics_used": "",
            "threshold": "",
            "confidence": "low",
            "reason": "用户明确要求拆解，跳过爆款判定",
            "sum_kind": "",
            "warnings": warnings,
        }

    for step in (t1_reads(rec, th, warnings), t2_ces(rec, th, warnings)):
        if step:
            step["warnings"] = list(dict.fromkeys(warnings))
            return step
    t3 = t3_relative(rec, batch, th, warnings)
    if t3:
        t3["warnings"] = list(dict.fromkeys(warnings))
        return t3

    # ── T4 不可判定：说清是哪一种，按「先看数据、再看配置、最后看样本」排优先级 ──
    reads = rec["metrics"].get("reads")
    entry, where = pick_entry(th, rec["platform"], "ces")
    _, have, _ = ces_score(rec, ces_weights(entry or {}))
    # T2 要绝对阈值，T3 只要权重；两者都不成立才算「没有可用阈值」
    has_weights = bool(entry and (entry.get("weights") or True))
    t3_ready = has_weights

    if not is_numeric(reads) and not have:
        kind, why = "U1", "两平台 reads 均为 unsupported，四项互动数也全缺，无任何可算通道"
    elif len(have) < 2:
        kind, why = "U2", f"CES 的四项里仅 {len(have)} 项有值（至少需要两项）"
    elif not t3_ready:
        kind, why = "U6", f"{where} 没有 CES 权重，T2 与 T3 都无法计算"
    elif len(batch) < 5:
        kind, why = "U4", f"T3 需 ≥5 条同批记录，当前 {len(batch)} 条"
    else:
        kind, why = "U5", "T3 要求全部 metrics_verified = true，本批含未校验记录"
    return {
        "verdict": "undecided",
        "channel": "T4",
        "channel_name": "不可判定",
        "metrics_used": "，".join(f"{k} = {rec['metrics'][k]['value']}" for k in have) or "无可用互动数",
        "threshold": "",
        "confidence": "low",
        "reason": f"{kind}：{why}",
        "sum_kind": "",
        "undecided_kind": kind,
        "warnings": list(dict.fromkeys(warnings)),
    }


# ─────────────────────────── 输出 ───────────────────────────

def to_markdown(rec: dict, res: dict) -> str:
    gap = ""
    if res["verdict"] in ("not_viral", "undecided"):
        gap = res["reason"]
    return "\n".join([
        "## 爆款判定",
        "",
        f"- 判定结论: {res['verdict']}",
        f"- 判定通道: {res['channel']} {res['channel_name']}",
        f"- 使用指标: {res['metrics_used'] or '—'}",
        f"- 阈值与来源: {res['threshold'] or '—'}",
        f"- 数据可信度: {res['confidence']}",
        f"- 判定依据: {res['reason']}",
        f"- 不拆解原因: {gap or '—'}",
        f"- 强制拆解: {'是' if res['verdict'] == 'forced' else '否'}",
    ])


def main() -> int:
    ap = argparse.ArgumentParser(description="爆款判定（判定链 T1→T4，CES 口径）")
    ap.add_argument("--target", type=Path, required=True, help="要判定的 note-record.md")
    ap.add_argument("--batch", type=Path, nargs="*", default=[],
                    help="同批其他记录，用于 T3 相对判定；目标记录会自动并入")
    ap.add_argument("--force", action="store_true", help="用户明确要求拆解时跳过判定")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--md", action="store_true", help="输出可直接粘进 note-analysis.md 的小节")
    args = ap.parse_args()

    if not args.target.exists():
        print(f"找不到文件：{args.target}", file=sys.stderr)
        return 2

    rec = load_record(args.target)
    batch = [rec] + [load_record(p) for p in args.batch if p.exists()]
    th = load_thresholds([])
    res = judge(rec, batch, th, args.force)

    if args.md:
        print(to_markdown(rec, res))
    elif args.json:
        print(json.dumps({"record": rec["name"], **res}, ensure_ascii=False, indent=2))
    else:
        print(f"记录：{rec['name']}（{rec['platform']} / {rec['collector']}）")
        print(f"  结论：{res['verdict']}　通道：{res['channel']} {res['channel_name']}"
              f"　可信度：{res['confidence']}")
        if res["metrics_used"]:
            print(f"  指标：{res['metrics_used']}")
        if res["threshold"]:
            print(f"  阈值：{res['threshold']}")
        print(f"  依据：{res['reason']}")
        for w in res.get("warnings", []):
            print(f"  [提醒] {w}")
        if res["verdict"] in ("not_viral", "undecided"):
            print("  闸门关闭：不得进入拆解（note-analysis.md §零）")

    return 0 if res["verdict"] in ("viral", "forced") else 1


if __name__ == "__main__":
    sys.exit(main())
