#!/usr/bin/env python3
"""把 MediaCrawler 的采集产物适配成本项目契约格式。

    python3 adapt_mediacrawler.py <MediaCrawler 的 jsonl 或 json>
    python3 adapt_mediacrawler.py <文件> --json --out note.json

**只做映射，不发起任何请求。** MediaCrawler 是独立项目、独立虚拟环境，
本脚本**不 import 它的任何模块**，只读它写出的文件。这样两边的依赖与
版本互不影响，MediaCrawler 升级也不会拖垮本技能。

适配层的位置见 `references/mediacrawler-capture.md`：

    MediaCrawler（子进程，自己的 venv）→ jsonl → 本脚本 → 契约记录

## 三条必须如实转述的限制

1. **互动数是约数。** MediaCrawler 的 `liked_count` 返回 `'1.5万'` 这种
   页面渲染值，不是接口原始整数。精度一律按 `_note.parse_count` 判定，
   `metrics_verified` 固定 `false`。
2. **作者是脱敏值。** MediaCrawler 内部把昵称替换成 `O***狗`、user_id
   换成哈希，这是它防骚扰的有意设计。`author_masked = true` 如实标出，
   不要把它当成完整昵称去做账号分析。
3. **图片没有宽高。** 它的 `image_list` 只有 URL，逗号分隔，不带尺寸。
   `width` / `height` 留空，**不要按 3:4 去猜**。

只依赖 Python 标准库。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _note import display_fill, clean_xhs_desc, clean_wechat_desc, parse_count  # noqa: E402

# MediaCrawler 的 platform 取值 → 本项目的 platform 取值
PLATFORM_MAP = {"xhs": "xiaohongshu", "wechat": "wechat"}

# 这条通道固定用哪个 collector。它跟 xhs_page 的区别是「复用真实登录态」
# 而不是「换 UA」，所以必须单独一档，不能混标成 xhs_page。
COLLECTOR = {"xiaohongshu": "xhs_cdp", "wechat": "wechat_page"}

# MediaCrawler 的互动数字段 → 契约字段
METRIC_KEYS = (
    ("liked_count", "likes"),
    ("collected_count", "collects"),
    ("comment_count", "comments"),
    ("share_count", "shares"),
)


def _split(s: str | None) -> list[str]:
    """MediaCrawler 把列表压成逗号分隔字符串，这里拆回来。"""
    return [p.strip() for p in (s or "").split(",") if p.strip()]


def _int_or_none(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def adapt(item: dict, collector_override: str | None = None) -> dict:
    """一条 MediaCrawler 记录 → 一条契约记录。

    不判断内容好坏，不补页面上没有的字段，不改数值精度。
    """
    platform = PLATFORM_MAP.get(item.get("platform") or "", "")
    if not platform:
        # MediaCrawler 的 jsonl 不带 platform 字段，从 collector 或调用方推断
        platform = "xiaohongshu"
    collector = collector_override or COLLECTOR.get(platform, "xhs_cdp")

    notes: list[str] = []
    if collector == "xhs_cdp":
        notes.append(
            "经 MediaCrawler CDP 通道获取：复用本机已登录 Chrome，"
            "不是公开接口，互动数为页面渲染值"
        )
    else:
        notes.append("经 MediaCrawler 通道获取")

    raw_desc = item.get("desc") or ""
    raw_tags = _split(item.get("tag_list"))

    if platform == "xiaohongshu":
        body, tags, clean = clean_xhs_desc(raw_desc, raw_tags or None)
    else:
        body, tags, clean = clean_wechat_desc(raw_desc)
        # MediaCrawler 已把微信话题解析进 tag_list，优先用它。
        # 只靠 clean_wechat_desc 从正文切，遇到「正文无标签、标签在别处」会得 0 个。
        if raw_tags:
            tags = raw_tags
            clean.append("话题取自 tag_list")
    notes.extend(clean)

    # ── 互动数：按值判精度，全部标 page 来源 ──
    metrics: dict[str, dict] = {}
    for mkey, ckey in METRIC_KEYS:
        value, precision = parse_count(item.get(mkey))
        metrics[ckey] = {
            "value": value,
            "precision": precision,
            # 有值就标 page：这些数来自页面渲染，不是接口原始返回值
            "source": "page" if value is not None else "",
        }
    # 阅读量两个平台都不公开，保留这一行说明「查过」
    metrics["reads"] = {"value": None, "precision": "unsupported", "source": ""}

    # ── 媒体 ──
    urls = _split(item.get("image_list"))
    pages = [
        {
            "seq": n,
            "kind": "image",
            "url": u,
            # MediaCrawler 不给宽高。留空，不按 3:4 猜
            "width": None,
            "height": None,
            "note": "封面" if n == 1 else "",
        }
        for n, u in enumerate(urls, 1)
    ]
    if urls:
        notes.append("图片只有 URL，无宽高：MediaCrawler 的 image_list 不带尺寸")

    # ── 作者 ──
    author = (item.get("nickname") or "").strip()
    author_masked = "***" in author or author.endswith("*")
    if author_masked:
        notes.append(
            "作者为脱敏值（MediaCrawler 防骚扰设计，首尾各留 1 字）。"
            "不得据此做账号识别或跨笔记聚合"
        )

    if item.get("video_url"):
        notes.append(f"该条含视频：{item['video_url'][:80]}")

    return {
        "platform": platform,
        "collector": collector,
        "note_id": item.get("note_id"),
        "url": item.get("note_url") or item.get("source_url") or "",
        "title": item.get("title") or "",
        "author": author,
        "author_masked": author_masked,
        "type": item.get("type") or "",
        "published_at_ms": _int_or_none(item.get("time")),
        "page_count": len(pages),
        "pages": pages,
        "body": body,
        "tags": tags,
        "metrics": display_fill(metrics),
        # 走过 CDP 通道，互动数一律不视为已校验（note-contract §2.5）
        "metrics_verified": False,
        "clean_notes": notes,
        "source": {
            "tool": "MediaCrawler",
            "raw_liked_count": item.get("liked_count"),
            "raw_collected_count": item.get("collected_count"),
            "raw_comment_count": item.get("comment_count"),
            "raw_share_count": item.get("share_count"),
        },
    }


def _load(path: Path) -> list[dict]:
    """读 jsonl（每行一条）或 json（数组 / 单对象）。

    **不能按首字符判断**：jsonl 的每一行也是 `{` 开头。
    """
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        data = json.loads(text)
        return data if isinstance(data, list) else [data]
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) == 1:
        return [json.loads(lines[0])]
    return [json.loads(ln) for ln in lines]


def main() -> int:
    ap = argparse.ArgumentParser(
        description="把 MediaCrawler 产物适配成本项目契约格式（只读，不发请求）"
    )
    ap.add_argument("source", help="MediaCrawler 写出的 jsonl / json 文件")
    ap.add_argument("--platform", choices=["xiaohongshu", "wechat"],
                    help="强制指定平台；不给则按记录内容推断")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    ap.add_argument("--out", type=Path, help="把 JSON 写到文件")
    args = ap.parse_args()

    p = Path(args.source)
    if not p.is_file():
        print(f"错误：找不到文件 {p}", file=sys.stderr)
        return 1

    try:
        records = _load(p)
    except json.JSONDecodeError as e:
        print(f"错误：不是合法的 JSON / JSONL —— {e}", file=sys.stderr)
        return 1

    if not records:
        print("错误：文件里没有记录", file=sys.stderr)
        return 1

    out = []
    for rec in records:
        if args.platform:
            rec = {**rec, "platform": args.platform}
        out.append(adapt(rec))

    payload = out[0] if len(out) == 1 else out

    if args.out:
        args.out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for r in out:
            print(f"note_id：{r['note_id']}")
            print(f"平台：{r['platform']}　collector：{r['collector']}")
            print(f"标题：{r['title'] or '（空）'}")
            print(f"作者：{r['author'] or '（空）'}"
                  f"{'（脱敏）' if r['author_masked'] else ''}")
            print(f"页数：{r['page_count']}　正文：{len(r['body'])} 字　"
                  f"话题：{len(r['tags'])} 个")
            for k in ("likes", "collects", "comments", "shares"):
                v = r["metrics"][k]
                # 缺失按 0 显示，但标明是兜底，不让人读成「真的是 0 赞」
                tail = "未取到，按 0" if v["display_filled"] else v["precision"]
                print(f"  {k:9}{v['display']}（{tail}）")
            print(f"  {'reads':9}unsupported（平台不公开）")
            for n in r["clean_notes"]:
                print("提醒：" + n)
            print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
