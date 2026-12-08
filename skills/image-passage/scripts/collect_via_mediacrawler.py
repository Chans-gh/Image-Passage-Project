#!/usr/bin/env python3
"""调用 MediaCrawler 采集，产出本项目的契约记录或候选表。

    # 单篇：用户点名了一条链接 → 产出契约记录
    python3 collect_via_mediacrawler.py --type detail --id "<链接>"

    # 搜索：只出候选表，供人挑，不产契约记录
    python3 collect_via_mediacrawler.py --type search --keywords 低情商 --platform xhs

MediaCrawler 的路径按这个顺序找：`--home` → 环境变量 `MEDIACRAWLER_HOME`。

## 小红书走 CDP 的两个前提

不只是「端口开着」：

1. Chrome 要勾选 Allow remote debugging，`127.0.0.1:9222` 在监听；
2. **连接时 Chrome 会弹「要允许远程调试吗？」，60 秒内必须点「允许」。**

第 2 条最容易漏：端口通不代表连得上。没点允许，CDP 连不上，MediaCrawler
会静默回退到没有登录态的新实例（退出码 4）。

## 为什么 detail 与 search 的产出不同

`--type detail` 是用户点名了一条链接，记录里 `authorized_by` 能写成
`user_link`，可以进契约。

`--type search` 是批量发现。它**不进契约**：批量搜索的产物如果直接落成
记录，等于 `batch_scan`，与 `note-contract.md` §2.1.1 的禁令冲突。所以
搜索只输出候选表（标题、类型、页数、封面、链接），由人挑出想要的，再逐条走
detail。**候选表不带互动数、不排序**：约数拿来排序等于当精确值用，排序本身
也是在替用户判断哪条更值得学。

## 依赖

本脚本只用标准库。MediaCrawler 有自己的虚拟环境，**通过子进程调用**，
不 import、不共享依赖。
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adapt_mediacrawler import adapt  # noqa: E402


def _env_value(key: str) -> str:
    """从 .env 取值。用户在 .env 里配的东西，不该只能靠进程环境变量生效。"""
    try:
        from _common import load_env
    except ImportError:
        return ""
    return load_env()[0].get(key, "")


# MediaCrawler 里写死的 CDP 调试端口（config/base_config.py）
CDP_PORT = 9222

# 各平台在 MediaCrawler 里的命令行取值
PLATFORM_ARG = {"xiaohongshu": "xhs", "wechat": "wechat"}


def find_home(explicit: str | None) -> Path | None:
    """定位 MediaCrawler 目录。"""
    for cand in (explicit, os.environ.get("MEDIACRAWLER_HOME"), _env_value("MEDIACRAWLER_HOME")):
        if not cand:
            continue
        p = Path(cand).expanduser()
        if (p / "main.py").is_file():
            return p
    return None


def python_of(home: Path) -> str | None:
    """用 MediaCrawler 自己的解释器，避免串环境。"""
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        p = home / rel
        if p.is_file():
            return str(p)
    return None


def cdp_open(port: int = CDP_PORT, timeout: float = 1.5) -> bool:
    """探一下 CDP 端口有没有在听。

    **不能用 /json/version 判断**：Chrome 136+ 不再提供那个 HTTP 接口，
    访问会 404，但调试本身是好用的。只能测端口。
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _newest(home: Path, platform: str, crawler_type: str) -> Path | None:
    """取 MediaCrawler 本次写出的 contents 文件（按修改时间最新）。"""
    d = home / "data" / PLATFORM_ARG[platform] / "jsonl"
    if not d.is_dir():
        return None
    files = sorted(
        d.glob(f"{crawler_type}_contents_*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return files[0] if files else None


def _read_jsonl(path: Path) -> list[dict]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def _search_candidates(records: list[dict], platform: str) -> list[dict]:
    """搜索结果的候选表。**不产契约记录**，只给标题、类型、页数、封面、链接。

    **不列互动数、不排序。** 互动数是页面值（`1.5万` 这类约数），拿来排序等于把
    约数当精确值用；排序本身也是在替用户判断哪条更值得学，这一步没有可自动判定
    的标准（references/mediacrawler-capture.md §4.1）。
    """
    rows = []
    for r in records:
        urls = [u.strip() for u in (r.get("image_list") or "").split(",") if u.strip()]
        rows.append(
            {
                "note_id": r.get("note_id"),
                "title": r.get("title") or "",
                "type": r.get("type") or "",       # normal=图文 / video=视频
                "author": r.get("nickname") or "",
                "page_count": len(urls),
                "cover": urls[0] if urls else "",
                "url": r.get("note_url") or "",
            }
        )
    # 保持上游返回顺序，不排序
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(
        description="调用 MediaCrawler 采集（detail 出契约记录，search 只出候选表）"
    )
    ap.add_argument("--home", help="MediaCrawler 目录；也可用环境变量 MEDIACRAWLER_HOME")
    ap.add_argument("--platform", choices=["xiaohongshu", "wechat"], default="xiaohongshu")
    ap.add_argument("--type", choices=["detail", "search"], default="detail",
                    dest="crawler_type")
    ap.add_argument("--id", help="detail：链接或 ID，多条用逗号分隔")
    ap.add_argument("--keywords", help="search：关键词，多条用逗号分隔")
    ap.add_argument("--login", choices=["cookie", "qrcode"], default="cookie",
                    help="cookie 复用已登录会话；失效时才用 qrcode")
    ap.add_argument("--timeout", type=int, default=600, help="子进程超时秒数，默认 600")
    ap.add_argument("--skip-cdp-check", action="store_true",
                    help="小红书跳过 CDP 端口检查：端口不通时默认先拦下，确认要硬跑才加它。"
                         "微信走纯 HTTP，本来就不查这项")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--out", type=Path, help="把 JSON 写到文件")
    args = ap.parse_args()

    home = find_home(args.home)
    if not home:
        print(
            "错误：找不到 MediaCrawler。\n"
            "  用 --home 指定目录，或设环境变量 MEDIACRAWLER_HOME。\n"
            "  该目录下应有 main.py",
            file=sys.stderr,
        )
        return 2

    py = python_of(home)
    if not py:
        print(
            f"错误：{home} 下没有 .venv。先在其目录跑一次 uv sync",
            file=sys.stderr,
        )
        return 2

    if args.platform == "wechat" and args.crawler_type == "search":
        print(
            "错误：微信不支持关键词搜索（没有公开搜索接口）。\n"
            "  改用 --type detail --id <文章链接>",
            file=sys.stderr,
        )
        return 2

    # 小红书走 CDP，需要浏览器已开调试口
    if args.platform == "xiaohongshu" and not args.skip_cdp_check:
        if not cdp_open():
            print(
                f"错误：CDP 端口 {CDP_PORT} 没有监听，小红书采集走不通。\n"
                "  在 Chrome 打开 chrome://inspect/#remote-debugging，\n"
                "  勾选 Allow remote debugging for this browser instance，\n"
                "  看到 Server running at: 127.0.0.1:9222 即可。\n"
                "  注意：端口监听只是第一步。连接时 Chrome 会弹「要允许远程调试吗？」——\n"
                "  请守着屏幕，60 秒内点「允许」；点「取消」或超时会连不上，\n"
                "  点左边「在设置中关闭」会把调试关掉。\n"
                "  确认无误仍要跳过检查，加 --skip-cdp-check",
                file=sys.stderr,
            )
            return 3

    cmd = [
        py, "main.py",
        "--platform", PLATFORM_ARG[args.platform],
        "--lt", args.login,
        "--type", args.crawler_type,
    ]
    if args.crawler_type == "detail":
        if not args.id:
            print("错误：detail 模式需要 --id", file=sys.stderr)
            return 2
        cmd += ["--specified_id", args.id]
    else:
        if not args.keywords:
            print("错误：search 模式需要 --keywords", file=sys.stderr)
            return 2
        cmd += ["--keywords", args.keywords]

    started = time.time()
    print(f"[collect] {' '.join(cmd[1:])}", file=sys.stderr)

    # **不能 capture_output 全拦**：MediaCrawler 连 CDP 时会在浏览器弹确认框，
    # 终端同时打印「Please check your browser for a confirmation dialog」。
    # 全拦下来用户就不知道该点什么，只能干等超时。
    # 这里逐行读、原样转出，同时留全文用于事后判定。
    lines: list[str] = []
    try:
        proc = subprocess.Popen(
            cmd, cwd=str(home),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.append(line)
            sys.stderr.write(line)
            sys.stderr.flush()
        proc.wait(timeout=max(1, args.timeout - int(time.time() - started)))
    except subprocess.TimeoutExpired:
        proc.kill()
        print(
            f"错误：超时（{args.timeout}s）。扫码登录可能没完成，"
            "或平台限流。加大 --timeout 或先手动登录一次",
            file=sys.stderr,
        )
        return 1

    output = "".join(lines)

    # ── CDP 静默回退检测 ──
    # MediaCrawler 在 `launch_browser_with_cdp` 的 except 里直接调
    # `launch_browser`，拉起一个**全新的 Playwright 浏览器**。
    # 那不是用户的登录态，本通道的授权前提也就不成立了，
    # 必须当失败处理，不能当成「用真实会话采到了」。
    fell_back = "falling back to standard mode" in output
    used_cdp = "Successfully connected to browser" in output
    if fell_back and not used_cdp:
        hint = ""
        if "Executable doesn't exist" in output:
            hint = (
                "\n  回退后拉起新浏览器时缺少 Playwright 驱动。"
                "若确实要走回退，先在 MediaCrawler 目录跑 uv run playwright install；"
                "但更建议修好 CDP 而不是走回退。"
            )
        print(
            "错误：CDP 连接失败，MediaCrawler 已回退到全新浏览器实例。\n"
            "  回退实例没有你的登录态，数据与预期不符，本次不作数。\n"
            "  修法：在 Chrome 打开 chrome://inspect/#remote-debugging，\n"
            "  勾选 Allow remote debugging，然后重跑，\n"
            "  并在弹框「要允许远程调试吗？」出现后 60 秒内点「允许」\n"
            "  （点「取消」或超时会再次失败；点「在设置中关闭」会关掉调试）。"
            f"{hint}",
            file=sys.stderr,
        )
        return 4

    if proc.returncode != 0:
        tail = output[-2000:]
        print(f"错误：MediaCrawler 退出码 {proc.returncode}\n{tail}", file=sys.stderr)
        return 1

    out_file = _newest(home, args.platform, args.crawler_type)
    if not out_file:
        tail = output[-1500:]
        print(
            "错误：没有产出 contents 文件。常见原因：\n"
            "  - 登录态失效（用 --login qrcode 重扫）\n"
            "  - 链接无效或被删除\n"
            "  - 平台限流\n"
            f"原始输出尾部：\n{tail}",
            file=sys.stderr,
        )
        return 1

    # 只认本次调用写出的文件，避免读到上一次的旧数据
    if out_file.stat().st_mtime < started - 5:
        print(
            f"错误：{out_file.name} 是旧文件（早于本次调用），说明本次没有新产出。\n"
            "  检查登录态是否失效",
            file=sys.stderr,
        )
        return 1

    records = _read_jsonl(out_file)
    if not records:
        print(f"错误：{out_file} 里没有记录", file=sys.stderr)
        return 1

    # **只能取本次写出的记录。** MediaCrawler 的 jsonl 是累积追加的，
    # 直接整个文件读进来会把以前跑过的数据一起带出，看起来像成功、其实是旧数据。
    # 它每条记录带 last_modify_ts（写入时刻，毫秒），按本次启动时间过滤。
    started_ms = int(started * 1000)
    fresh = [r for r in records if (r.get("last_modify_ts") or 0) >= started_ms]
    if not fresh:
        print(
            f"错误：{out_file.name} 里没有本次新增的记录"
            f"（共 {len(records)} 条均为旧数据）。\n"
            "  通常是抓取实际失败但进程正常退出，检查登录态与链接",
            file=sys.stderr,
        )
        return 1
    records = fresh

    if args.crawler_type == "search":
        payload = {
            "mode": "candidates",
            "platform": args.platform,
            "keyword": args.keywords,
            "count": len(records),
            "warning": (
                "这是发现层的候选表，**不是契约记录**。"
                "批量搜索结果直接入契约等于 batch_scan，"
                "与 note-contract §2.1.1 冲突。请挑出要用的条目再走 --type detail"
            ),
            "candidates": _search_candidates(records, args.platform),
        }
    else:
        adapted = []
        for r in records:
            r = {**r, "platform": args.platform}
            rec = adapt(r)
            # detail 是用户点名的一条链接，授权依据可以写成 user_link
            rec["authorized_by"] = "user_link"
            adapted.append(rec)
        payload = adapted[0] if len(adapted) == 1 else adapted

    if args.out:
        args.out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if args.crawler_type == "search":
            print(f"关键词「{args.keywords}」共 {payload['count']} 条候选（不排序，不带互动数）：\n")
            for i, c in enumerate(payload["candidates"], 1):
                kind = "图文" if c["type"] == "normal" else "视频"
                print(f"{i:2}. [{kind}] {c['page_count']}图  {c['title'][:34]}")
                print(f"    封面 {c['cover'][:88]}")
                print(f"    链接 {c['url'][:100]}")
            print(f"\n提醒：{payload['warning']}")
        else:
            recs = payload if isinstance(payload, list) else [payload]
            for r in recs:
                print(f"note_id：{r['note_id']}")
                print(f"标题：{r['title'] or '（空）'}")
                print(f"作者：{r['author'] or '（空）'}"
                      f"{'（脱敏）' if r['author_masked'] else ''}")
                print(f"页数：{r['page_count']}　正文：{len(r['body'])} 字　"
                      f"话题：{len(r['tags'])} 个")
                print(f"collector：{r['collector']}　"
                      f"metrics_verified：{r['metrics_verified']}")
                for n in r["clean_notes"]:
                    print("提醒：" + n)
                print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
