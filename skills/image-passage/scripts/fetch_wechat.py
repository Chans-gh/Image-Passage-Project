#!/usr/bin/env python3
"""微信图文取数：从公开页面读标题、正文、页数与内页图。

    python3 fetch_wechat.py <链接>
    python3 fetch_wechat.py <链接> --json
    python3 fetch_wechat.py <链接> --json --out note.json

**只取数，不写项目文件。** 归一化成 `note-record.md` 由调用方按
`references/note-contract.md` 完成，落盘后用 `check_note_record.py` 校验。

不带 Cookie、不带登录态、不读任何私有内容。互动数**不在本脚本范围内**：
微信不随链接下发互动数，只能由用户提供底部截图后读取。

取到内页图即属「页面通道」，记录的 `authorized_by` 必须是 `user_link`。

需要 requests。退出码：0 成功，1 取数失败，2 依赖缺失。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _note import clean_wechat_desc  # noqa: E402

# 桌面浏览器 UA。用 curl 默认 UA 会被 302 到验证码页，且最终仍是 200
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
# 页面把数字写成 '2560' * 1，先规整再匹配
MINIFIER = re.compile(r"'(-?\d+)'\s*\*\s*1")
ENTRY = re.compile(r"\{\s*cdn_url:\s*'([^']+)',\s*width:\s*(\d+),\s*height:\s*(\d+)")
FIELD = r"(?<![A-Za-z0-9_])%s:\s*(?:'((?:[^'\\]|\\.)*)'|(-?\d+))"


def pick(s: str, name: str):
    m = re.search(FIELD % name, s)
    if not m:
        return None
    return m.group(1) if m.group(1) is not None else m.group(2)


def cut(s: str, key: str) -> str:
    """取 `key: [` 起的数组原文，括号配平，跳过单引号字符串。"""
    m = re.search(key + r":\s*\[", s)
    if not m:
        return ""
    i = s.index("[", m.start())
    depth, inq = 0, False
    for j in range(i, len(s)):
        c = s[j]
        if c == "'" and s[j - 1] != "\\":
            inq = not inq
        if inq:
            continue
        depth += {"[": 1, "]": -1}.get(c, 0)
        if depth == 0:
            return s[i:j + 1]
    return ""


def cut_str(s: str, key: str) -> str | None:
    """取 `key: '…'` 的字符串值（跳过转义）。"""
    m = re.search(r"(?<![A-Za-z0-9_])" + key + r":\s*'", s)
    if not m:
        return None
    p = m.end()
    q, esc = p, False
    while q < len(s):
        c = s[q]
        if esc:
            esc = False
        elif c == "\\":
            esc = True
        elif c == "'":
            return s[p:q]
        q += 1
    return None


def title_of(s: str) -> str | None:
    """标题写成 `window.msg_title = window.title = '…' || ''`，不是键值对。"""
    m = re.search(r"window\.msg_title\s*=\s*window\.title\s*=\s*'((?:[^'\\]|\\.)*)'", s)
    return m.group(1) if m else None


def classify_failure(final_url: str, html: str) -> tuple[str, str]:
    """判定失败类型。返回 (类型, 给用户看的话)。

    微信的失败页**都是 200**，字节数也不可靠：验证码页约 18 KB，
    「参数错误」页却有 32 KB。**只能靠内容特征判**。
    """
    if "wappoc_appmsgcaptcha" in final_url:
        return "captcha", (
            "落在验证码页（请求被拦），不是笔记的问题。换 UA 后重试，"
            "不要把这条判成「不存在」"
        )
    if any(k in html for k in ("环境异常", "去验证", "完成验证", "拖动下方滑块")):
        return "captcha", "页面要求验证，判断为请求被拦，不是笔记的问题"
    if "参数错误" in html:
        return "not_found", "页面显示「参数错误」：链接无效或笔记不存在。记 failed，不要猜标题与页数"
    if "该内容已被发布者删除" in html or "内容不存在" in html:
        return "not_found", "页面显示内容已删除或不存在。记 failed，不填标题与页数"
    if any(k in html for k in ("此内容因违规无法查看", "该内容已被屏蔽", "涉嫌违规")):
        return "restricted", "内容被限制访问，非本技能可解。记 failed 并保留原始错误"
    if "请在微信客户端打开" in html:
        return "client_only", "该链接要求微信客户端打开，网页端取不到。记 failed"
    return "unknown", "未命中任何已知失败特征，记 failed；原页面请自行复核"


def parse(html: str) -> dict:
    s = MINIFIER.sub(r"\1", html)
    blk = cut(s, "picture_page_info_list")
    pages = [
        {"seq": n, "url": u, "width": int(w), "height": int(h)}
        for n, (u, w, h) in enumerate(ENTRY.findall(blk), 1)
    ]
    desc_raw = cut_str(s, "desc") or ""
    body, tags, notes = clean_wechat_desc(desc_raw)
    return {
        "platform": "wechat",
        "collector": "wechat_page",
        "note_id": None,
        "title": title_of(s),
        "author": pick(s, "nick_name"),
        "service_type": pick(s, "new_service_type"),
        "published_at": pick(s, "create_timestamp"),
        "published_at_local": pick(s, "create_time"),
        "page_count": len(pages),
        "pages": pages,
        "body": body,
        "tags": tags,
        "desc_raw": desc_raw,
        "clean_notes": notes,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="微信图文取数（只取数，不写项目文件）")
    ap.add_argument("url", help="https://mp.weixin.qq.com/s/<id>")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    ap.add_argument("--out", type=Path, help="把 JSON 写到文件")
    ap.add_argument("--raw", action="store_true", help="JSON 里保留未清洗的 desc")
    ap.add_argument("--timeout", type=int, default=30, help="超时秒数，默认 30")
    args = ap.parse_args()

    if not args.url.startswith("https://mp.weixin.qq.com/s/"):
        print("错误：链接必须以 https://mp.weixin.qq.com/s/ 开头", file=sys.stderr)
        return 1

    try:
        import requests
    except ImportError:
        print("错误：需要 requests：pip install requests", file=sys.stderr)
        return 2

    note_id = args.url.rstrip("/").rsplit("/", 1)[-1].split("?")[0]
    try:
        resp = requests.get(args.url, headers={"User-Agent": DESKTOP_UA}, timeout=args.timeout)
    except Exception as e:  # noqa: BLE001
        print(f"错误：请求失败——{type(e).__name__}: {e}", file=sys.stderr)
        return 1

    html = resp.text or ""
    data = parse(html)
    data["note_id"] = note_id
    data["source"] = {
        "url": args.url,
        "http_status": resp.status_code,
        "bytes": len(resp.content),
        "ua": "desktop",
        "cookies": "none",
    }

    ok = data["page_count"] > 0
    warnings: list[str] = []
    if not ok:
        kind, why = classify_failure(resp.url, html)
        warnings.append(why)
        data["failure_kind"] = kind
        if kind == "not_found":
            data["capture_status"] = "failed"
        elif data["title"]:
            # 能取到标题但没有内页图：大概率是长文，只做文字层
            data["capture_status"] = "partial"
            warnings.append(
                "取到标题但无 picture_page_info_list：大概率不是图文（长文）。"
                "按 wechat-capture.md §四 第 2 项只做文字层，不拆页"
            )
        else:
            data["capture_status"] = "failed"
    else:
        data["capture_status"] = "partial"  # 互动数未取，永远是 partial 起步
        if data["page_count"] >= 20:
            warnings.append("页数达到 20：前端只渲染前 20 页，可能被截断")
    data["warnings"] = warnings
    if not args.raw:
        data.pop("desc_raw", None)

    if args.out:
        args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"标题：{data['title'] or '（未取到）'}")
        print(f"作者：{data['author'] or '（未取到）'}")
        print(f"页数：{data['page_count']}")
        print(f"正文：{len(data['body'])} 字　话题：{len(data['tags'])} 个")
        print(f"状态：{data['capture_status']}　响应：{data['source']['http_status']}、{data['source']['bytes']:,} 字节")
        if data["tags"]:
            print("话题：" + "、".join(data["tags"]))
        for w in warnings:
            print("提醒：" + w)
        print()
        print("落盘后必须填 authorized_by = user_link，否则 check_note_record.py 会拦。")
        print("互动数需用户提供底部截图后人工读取，本脚本不取。")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
