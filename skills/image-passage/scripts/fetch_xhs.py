#!/usr/bin/env python3
"""小红书取数：默认只解析 noteId 与 xsec_token，不取页面。

    python3 fetch_xhs.py <短链或完整链接或 24 位 id>
    python3 fetch_xhs.py <短链> --allow-page-channel
    python3 fetch_xhs.py <短链> --allow-page-channel --json

**页面通道默认关闭。** 不加 `--allow-page-channel` 时，脚本只做短链解析
（读 302 拿到 noteId 与 token），不发笔记页请求。

启用页面通道 = 换移动 UA 绕过客户端的登录判断，属规避访问控制。
只有在**用户点名了这一条链接**（记录里 `authorized_by: user_link`）时才该加这个参数。
不加参数时本脚本拿不到内页图——这是有意的。

不带 Cookie、不存凭据。需要 requests。
退出码：0 成功，1 解析失败，2 依赖缺失。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _note import clean_xhs_desc, display_fill, parse_count  # noqa: E402

# 移动 UA 是页面通道唯一的决定变量；桌面 UA 会落登录页
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
PATHS = re.compile(r"/(?:explore|discovery/item|note)/([0-9a-f]{24})")
BARE_ID = re.compile(r"^[0-9a-f]{24}$")
SHORT = re.compile(r"https?://xhslink\.(?:cn|com)/o/[0-9A-Za-z]+")


def resolve(url: str, timeout: int) -> tuple[str | None, str | None, list[str]]:
    """短链 → (noteId, xsec_token, 说明)。只读第一跳，不跟到落地页。"""
    notes: list[str] = []
    idm = PATHS.search(url)
    if idm:
        note_id = idm.group(1)
    elif BARE_ID.match(url.strip()):
        note_id = url.strip()
        notes.append("输入是裸 noteId，无可用的 xsec_token")
    else:
        import requests

        try:
            r = requests.get(url, headers={"User-Agent": MOBILE_UA},
                             timeout=timeout, allow_redirects=False)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"短链请求失败——{type(e).__name__}: {e}") from e
        loc = r.headers.get("Location", "") or ""
        if not loc:
            raise RuntimeError(f"短链没有返回 302（HTTP {r.status_code}），可能已失效")
        notes.append(f"短链 → 302（{len(r.content)} 字节）")
        m = PATHS.search(loc)
        if not m:
            # 伪造或失效的短码会 302 到首页，不是报错
            raise RuntimeError(f"302 目标里没有 noteId：{loc[:120]}")
        note_id = m.group(1)
        url = loc if loc.startswith("http") else "https://www.xiaohongshu.com" + loc

    tok = re.search(r"[?&]xsec_token=([^&]+)", url)
    token = tok.group(1) if tok else None
    return note_id, token, notes


def state(html: str) -> dict:
    """取 window.__SETUP_SERVER_STATE__ 并解析。

    不用 __INITIAL_STATE__：它含 `jsAssetsList:undefined`，json.loads 会崩。
    """
    m = re.search(r"window\.__SETUP_SERVER_STATE__\s*=\s*\{", html)
    if not m:
        return {}
    i = html.index("{", m.start())
    depth, inq, esc = 0, False, False
    for j in range(i, len(html)):
        c = html[j]
        if esc:
            esc = False
            continue
        if c == "\\":
            esc = True
            continue
        if c == '"':
            inq = not inq
            continue
        if inq:
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(html[i:j + 1])
                except json.JSONDecodeError:
                    return {}
    return {}


def parse_note(html: str) -> dict:
    nd = state(html).get("LAUNCHER_SSR_STORE_PAGE_DATA", {}).get("noteData") or {}
    ii = nd.get("interactInfo") or {}
    u = nd.get("user") or {}
    tag_list = [t.get("name") for t in (nd.get("tagList") or []) if t.get("name")]
    body, tags, notes = clean_xhs_desc(nd.get("desc") or "", tag_list)
    metrics = {}
    for key, name in (("likedCount", "likes"), ("collectedCount", "collects"),
                      ("commentCount", "comments"), ("shareCount", "shares")):
        v, p = parse_count(ii.get(key))
        metrics[name] = {"value": v, "precision": p,
                         "source": "page" if v is not None else ""}
    metrics["reads"] = {"value": None, "precision": "unsupported", "source": ""}
    ts = nd.get("time")
    return {
        "platform": "xiaohongshu",
        "collector": "xhs_page",
        "note_id": nd.get("noteId"),
        "title": nd.get("title"),
        "author": u.get("nickName"),      # 大写 N，写 nickname 会静默拿到 None
        "type": nd.get("type"),
        "published_at_ms": ts,            # 毫秒
        "page_count": len(nd.get("imageList") or []),
        "pages": [
            {"seq": n, "url": p.get("url"), "width": p.get("width"), "height": p.get("height")}
            for n, p in enumerate(nd.get("imageList") or [], 1)
        ],
        "body": body,
        "tags": tags,
        "metrics": display_fill(metrics),
        "clean_notes": notes,
        "goods": nd.get("goodsInfoList") or [],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="小红书取数（页面通道默认关闭）")
    ap.add_argument("url", help="短链 / 完整链接 / 24 位 noteId")
    ap.add_argument("--allow-page-channel", action="store_true",
                    help="启用页面通道取内页图。仅在用户点名了这一条链接时使用")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    ap.add_argument("--out", type=Path, help="把 JSON 写到文件")
    ap.add_argument("--timeout", type=int, default=30, help="超时秒数，默认 30")
    args = ap.parse_args()

    try:
        import requests  # noqa: F401
    except ImportError:
        print("错误：需要 requests：pip install requests", file=sys.stderr)
        return 2

    try:
        note_id, token, notes = resolve(args.url, args.timeout)
    except RuntimeError as e:
        print(f"错误：{e}", file=sys.stderr)
        return 1

    data: dict = {
        "platform": "xiaohongshu",
        "note_id": note_id,
        "xsec_token_present": bool(token),
        "source": {"input": args.url, "ua": "mobile" if args.allow_page_channel else "n/a"},
        "warnings": notes,
    }

    if not args.allow_page_channel:
        # 不产生记录，因此不给 collector——白名单里没有「只解析」这一档
        data["page_channel"] = "disabled"
        data["warnings"].append(
            "页面通道未启用：只解析到 noteId 与 token，未请求笔记页，"
            "因此没有标题、正文与内页图。要拿全量数据请加 --allow-page-channel（须用户点名这条链接）"
        )
        if not token:
            data["warnings"].append("无 xsec_token：即使启用页面通道也会落 /404/sec_*")
    else:
        if not token:
            print("错误：没有 xsec_token，页面通道取不到数据（会跳 /404/sec_*）", file=sys.stderr)
            return 1
        url = (f"https://www.xiaohongshu.com/explore/{note_id}"
               f"?xsec_token={token}&xsec_source=pc_share")
        try:
            r = requests.get(url, headers={"User-Agent": MOBILE_UA},
                             timeout=args.timeout, allow_redirects=True)
        except Exception as e:  # noqa: BLE001
            print(f"错误：请求失败——{type(e).__name__}: {e}", file=sys.stderr)
            return 1
        html = r.text or ""
        data.update(parse_note(html))
        data["source"].update({
            "url": r.url,
            "http_status": r.status_code,
            "bytes": len(r.content),
            "cookies": "none",
        })
        data["note_id"] = note_id  # 以短链解析出的为准
        if data["page_count"] == 0:
            # 三种失败都是 200，只能靠落地地址与字段判定
            if "/login" in r.url:
                data["warnings"].append(
                    "落在登录页：UA 没生效或 token 失效。这是「要求登录」，不是笔记不存在"
                )
            elif "/404/sec_" in r.url:
                data["warnings"].append(
                    "落在 /404/sec_*：笔记不存在或已下架，换 UA 也没用"
                )
            else:
                data["warnings"].append("未解析出 imageList，判失败")
            data["capture_status"] = "failed"
        else:
            data["capture_status"] = "ok" if token else "partial"
            data["warnings"].append(
                "页面通道数据：metrics_verified 必须记 false，互动数可能是约数（approx）"
            )

    if args.out:
        args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"noteId：{note_id}")
        print(f"xsec_token：{'有' if token else '无'}")
        if data.get("page_channel") == "disabled":
            print("页面通道：未启用（默认）")
        else:
            print(f"标题：{data.get('title') or '（未取到）'}")
            print(f"作者：{data.get('author') or '（未取到）'}")
            print(f"页数：{data.get('page_count', 0)}")
            print(f"正文：{len(data.get('body') or '')} 字　话题：{len(data.get('tags') or [])} 个")
            m = data.get("metrics") or {}
            for k in ("likes", "collects", "comments", "shares"):
                v = m.get(k) or {}
                # 缺失按 0 显示，但标明是兜底，不让人读成「真的是 0 赞」
                tail = "未取到，按 0" if v.get("display_filled") else v.get("precision")
                print(f"  {k:9}{v.get('display', 0)}（{tail}）")
        for w in data["warnings"]:
            print("提醒：" + w)

    return 0 if data.get("capture_status") != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
