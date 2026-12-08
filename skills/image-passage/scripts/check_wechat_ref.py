#!/usr/bin/env python3
"""微信参照笔记记录检查：字段是否齐、口径是否对。

    python3 check_wechat_ref.py <项目>/inputs/wechat-ref.md
    python3 check_wechat_ref.py <项目>/inputs/wechat-ref.md --json

检查的是**记录本身**，不抓页面、不读截图、不判断内容好坏。抓取与读图在
references/wechat-capture.md 定义的流程里完成，本脚本只做落地后的体检。

查四类问题：
  1. 必填缺失：url、title、author、page_count、topic、likes、shares
  2. 口径错误：链接域名不对；author 填成 gh_ / phacct_ 开头的 ID；
     互动数写成非整数；缺数据时填 0 而不是「未显示」「未开留言」
  3. 页序不全：表里页数少于 page_count；角色为空却没写「判不出」；
     依据为空，或依据里只有尺寸/文件名而没有「看到什么」
  4. 状态矛盾：capture_status 为 failed 却填了 title 等字段

只依赖标准库。退出码：有 error 时为 1，只有 warning 时为 0。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# 角色白名单：与 content-templates.md 第六节一致，不新造分类
ROLES = {
    "封面 P1": ("封面", "p1", "cover"),
    "起始内页": ("起始", "开头"),
    "中间页": ("中间",),
    "目录页": ("目录",),
    "收束页": ("收束", "收尾", "结尾"),
}
ROLE_FLAT = [k for k in ROLES] + [a for v in ROLES.values() for a in v]

# 互动字段缺数据时的合法写法
MISSING_OK = {
    "favs": {"未显示", ""},
    "comments": {"未开留言", "未填", "未显示", ""},
    "reads": {"未显示", ""},
}

REQUIRED = ["url", "title", "author", "page_count", "topic", "likes", "shares"]


def read_sections(text: str) -> dict[str, list[str]]:
    """按 `## 标题` 切块，返回 {小节名: 行列表}。"""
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
    """读 `- key: value`；去掉行尾的 HTML 注释（模板里用来写说明）。

    与其余五个脚本的 read_kv 保持一致：模板习惯在值后面跟一段 `<!-- 说明 -->`，
    不剥就会把说明当成值的一部分，后面拿 url / title 去比对时对不上，
    报出来的错却与「多了个注释」毫无关系，很难定位。
    """
    kv: dict[str, str] = {}
    for line in lines:
        m = re.match(r"^\s*-\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$", line)
        if m:
            kv[m.group(1)] = re.sub(r"<!--.*?-->", "", m.group(2)).strip()
    return kv


def read_pages(lines: list[str]) -> list[dict[str, str]]:
    """读页序表：跳过表头与分隔行，按 | 切列。"""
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
            rows.append({"page": cells[0], "role": cells[1], "subject": cells[2], "basis": cells[3]})
    return rows


def is_int_like(v: str) -> bool:
    return bool(re.fullmatch(r"\d+", v.strip()))


def check(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    secs = read_sections(text)
    issues: list[dict] = []

    def err(code: str, field: str, detail: str) -> None:
        issues.append({"level": "error", "code": code, "field": field, "detail": detail})

    def warn(code: str, field: str, detail: str) -> None:
        issues.append({"level": "warning", "code": code, "field": field, "detail": detail})

    src = read_kv(secs.get("来源", []))
    user = read_kv(secs.get("用户说明", []))
    inter = read_kv(secs.get("互动（用户截图读取）", []))

    # ── 1. 必填 ──
    merged = {**src, **user, **inter}
    for key in REQUIRED:
        if not merged.get(key, "").strip():
            err("missing-required", key, f"必填字段 {key} 为空")

    # ── 2. 口径 ──
    url = src.get("url", "")
    if url and not url.startswith("https://mp.weixin.qq.com/s/"):
        err("bad-url", "url", "链接必须以 https://mp.weixin.qq.com/s/ 开头")

    author = src.get("author", "")
    if author and re.match(r"^(gh_|phacct_)", author):
        err("author-is-id", "author", "author 填的是公众号 ID，应填页面显示的昵称")

    st = src.get("service_type", "")
    if st and st.strip() not in ("8", "1", "0"):
        err("bad-service-type", "service_type", "service_type 只能是 8 / 1 / 0")

    pc = src.get("page_count", "")
    if pc:
        if not is_int_like(pc):
            err("bad-page-count", "page_count", "page_count 应为整数")
        elif not (1 <= int(pc) <= 20):
            err("page-count-range", "page_count", "page_count 应在 1～20；超过 20 记 20 并注明前端截断")

    cap = src.get("capture_status", "")
    if cap and cap not in ("ok", "partial", "failed"):
        err("bad-capture-status", "capture_status", "capture_status 只能是 ok / partial / failed")
    if cap == "failed" and src.get("title", "").strip():
        err("status-conflict", "capture_status", "抓取失败却填了标题，二者矛盾")

    for key in ("likes", "shares"):
        v = merged.get(key, "").strip()
        if v and not is_int_like(v):
            err("bad-number", key, f"{key} 应为非负整数，当前为「{v}」")

    for key, allowed in MISSING_OK.items():
        v = merged.get(key, "").strip()
        if v in ("0", "0 条"):
            warn("zero-for-missing", key,
                 f"{key} 填了 0；若实际是「看不到」，应写 {sorted(x for x in allowed if x) or ['未显示']}，"
                 "两者含义不同")

    approx = inter.get("approx", "").strip().lower()
    if approx and approx not in ("true", "false"):
        err("bad-approx", "approx", "approx 只能是 true / false")
    if approx == "true":
        for key in ("likes", "shares", "favs", "reads"):
            v = merged.get(key, "").strip()
            if v and is_int_like(v) and int(v) in (12000, 100000, 1000000):
                warn("approx-round", key, f"{key} 是 {v}，像是约数换算的下限值，请确认原始显示")

    shot_checked = inter.get("shot_checked", "")
    if shot_checked and "未核对" in shot_checked:
        warn("shot-unchecked", "shot_checked", "截图作者与链接作者未核对，无法排除截错图")

    # ── 3. 页序 ──
    pages = read_pages(secs.get("页序", []))
    if not pages:
        err("no-pages", "页序", "页序表为空，至少要有 P1")
    else:
        if pc and is_int_like(pc) and len(pages) != int(pc):
            err("page-mismatch", "页序",
                f"页序表有 {len(pages)} 行，page_count 是 {pc}")
        for row in pages:
            role = row["role"].strip()
            basis = row["basis"].strip()
            if not role:
                if "判不出" not in basis and "未评估" not in basis:
                    err("role-empty", row["page"],
                        f"{row['page']} 角色为空，且依据没写「判不出」或「未评估」")
            elif role not in ROLE_FLAT:
                err("role-unknown", row["page"],
                    f"{row['page']} 角色「{role}」不在 content-templates.md 第六节的五个角色里")
            if not basis:
                err("basis-empty", row["page"], f"{row['page']} 依据为空；看不到就写「判不出（原因）」")
            elif re.fullmatch(r"[\d\s×x*,，.。]+", basis.replace("P", "")):
                err("basis-from-size", row["page"],
                    f"{row['page']} 依据只有尺寸或数字，不能用来推断画面内容")

    return {
        "file": str(path),
        "checks": len(REQUIRED) + 10 + len(pages),
        "pages": len(pages),
        "issues": issues,
        "errors": sum(1 for i in issues if i["level"] == "error"),
        "warnings": sum(1 for i in issues if i["level"] == "warning"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="微信参照笔记记录检查")
    ap.add_argument("ref", type=Path, help="inputs/wechat-ref.md")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    if not args.ref.exists():
        print(f"找不到文件：{args.ref}", file=sys.stderr)
        return 1

    report = check(args.ref)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"文件：{report['file']}")
        print(f"页序：{report['pages']} 行")
        if not report["issues"]:
            print("没有发现问题。")
        for it in report["issues"]:
            tag = "错误" if it["level"] == "error" else "提醒"
            print(f"  [{tag}] {it['field']}：{it['detail']}")
        print(f"错误 {report['errors']}，提醒 {report['warnings']}")
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
