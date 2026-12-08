#!/usr/bin/env python3
"""提示词检查：序号角标有没有写清「块里放什么」、块宽是不是固定的。

    python3 check_prompt.py <项目>/pages                 # 扫全部 P*/prompt.md
    python3 check_prompt.py <项目>/pages/P01/prompt.md    # 单个
    python3 check_prompt.py <项目>/pages --json
    python3 check_prompt.py <项目>/pages --strict         # 提醒升级为错误

为什么单独一个脚本、不并进 `check_copy.py`：两者查的是不同阶段的产物。
`check_copy.py` 查文案与规格单（还没出图），本脚本查编译好的提示词（出图前最后一道）。
混在一起会让「文案没写好」和「提示词编译漏了」共用一个出口。

## 查什么

只查一件事：**声明了序号角标，却没写清角标里放什么。**

2026-12-08 实测（`render-routing.md` §5.1、`prompt-recipes.md` §1.2），同一句
「序号标签用深红色块」两次生成得到两种东西：

| 模型的选择 | 后果 |
|---|---|
| 自己编词「先一」「再一」「最后」 | 多出无意义文字，还与正文「最后下叶菜」重复 |
| 把整句正文塞进块里「先下耐煮的」 | 块宽随字数变，三个块参差；序号语义丢失 |

**模型不认为自己在新增文字**——它认为在实现第 4 层的「序号标签」。所以这条
没法靠第 8 层「不要多余文字」兜住，只能在源头写清。

## 判据为什么是全文而不是只看第 4 层

真实提示词（`image-passage-work/低情商12格清单/P01`）第 4 层只写
「编号角标（实心小圆＋白色数字）」，具体序号值在第 3 层「数字 1 到 12」
和第 5 层「序号「1」」。**只查第 4 层会把这种完全合规的写法误报成缺陷。**

所以判据是：全文声明了序号角标 → 全文任一处说明了序号内容即算写清。
位置词（「块内」「角标内」）和值（「序号「1」」「数字 1」）都接受。

## 严重程度默认是「提醒」

理由与 `title-back-repeat` 相同：写法多样，判据是字符串匹配，误报会让用户
去改本来正确的提示词。**想要拦下来加 `--strict`**，此时退出码为 1。

## 不读图片、不判画面好坏

只读 `prompt.md` 的 ```text 代码块（没有代码块时读全文），与
`call_image_api.py` 的口径一致。只依赖标准库。退出码：有 error 为 1。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# 声明了「页面上有带序号的色块/角标」。
# 只收明确的序号语义词——「色块」单独出现不算（背景分区不是序号）。
BADGE_DECL = re.compile(
    r"(?:编号|序号)\s*(?:角标|标签|色块|徽标|方块|圆标|标记)"
    r"|(?:数字|编号)\s*角标"
)

# 全文任一处说明了「角标里装什么」。
# 值：序号「1」、数字 1、标 1～3、01/02/03
# 位置：块内、角标内、色块内、圆内
CONTENT_DECL = (
    re.compile(r"序号\s*[「\"'（(]?\s*\d"),
    re.compile(r"数字\s*[「\"'（(]?\s*\d"),
    re.compile(r"数字\s*[1-9]\s*[到至~～\-—]\s*\d"),
    re.compile(r"块内|色块内|角标内|标签内|圆内|徽标内"),
    re.compile(r"只有数字|只放数字|只写数字|只标数字|不写文字|无文字"),
    re.compile(r"\b0[1-9]\b"),
)

# 明确表示「本页不用序号」——此时第 4 层的列举只是结构元素清单，不该报。
NO_BADGE = re.compile(
    r"不出现任何序号|不要序号|无序号|不用序号|不出现序号"
    r"|不出现任何编号|不要编号|无编号|不用编号"
)


def extract_prompt(text: str) -> str:
    """prompt.md 里如果有 ```text 代码块，只取第一个；否则取全文。"""
    m = re.search(r"```(?:text)?\s*\n(.*?)```", text, re.S)
    return m.group(1) if m else text


def check_text(prompt: str) -> list[dict]:
    """对一段提示词正文做检查，返回 issue 列表。"""
    issues: list[dict] = []
    if not BADGE_DECL.search(prompt):
        return issues
    if NO_BADGE.search(prompt):
        return issues
    if not any(p.search(prompt) for p in CONTENT_DECL):
        found = BADGE_DECL.search(prompt).group(0)
        issues.append({
            "code": "badge-no-content",
            "detail": (f"声明了「{found}」，但全文没写角标里放什么"
                       f"（既没写「块内只有数字 1／2／3」这类值，也没写「角标内」这类位置）。"
                       f"实测会自己编词（「先一」「再一」）或塞整句正文，块宽还会参差。"
                       f"写法见 prompt-recipes.md §1.2"),
        })
    return issues


# 不查「块宽是否固定」——想过、验过、撤掉了。
#
# 测 B 两次失败：第一次块内是自编的「先一」「再一」（都是 2 字，块宽正常），
# 第二次是把 6 字正文塞进块里（块宽参差）。**两次的根因都是「块内内容没写」，
# 块宽参差只是第二种错法的表现**，不是独立缺陷。
#
# 而且「什么等宽」在文本里定位不了：真实提示词 P01 写的是「格与格等宽等高」，
# 说的是格子不是角标，全文搜索会把它当成角标合规。收窄到角标所在句又会漏掉
# 写在别处的「12 个圆大小一致」。**判不准就不判**，只保留写进规则文档的建议。


def scan_one(path: Path, strict: bool) -> list[dict]:
    text = path.read_text(encoding="utf-8", errors="replace")
    out = []
    for it in check_text(extract_prompt(text)):
        it["level"] = "error" if strict else "warning"
        it["file"] = str(path)
        out.append(it)
    return out


def collect(path: Path) -> tuple[list[Path], bool]:
    """返回（待查文件列表, 是否目录模式）。"""
    if path.is_dir():
        return sorted(path.glob("P*/prompt.md")), True
    return ([path] if path.exists() else []), False


def main() -> int:
    ap = argparse.ArgumentParser(description="提示词检查：序号角标写清块内内容、块宽固定")
    ap.add_argument("path", type=Path,
                    help="<项目>/pages 目录，或单个 pages/P01/prompt.md")
    ap.add_argument("--strict", action="store_true",
                    help="把提醒升级为错误（退出码 1）。默认只提醒，不拦出图")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    files, dir_mode = collect(args.path)
    if dir_mode and not files:
        print(f"{args.path} 下没有找到 P*/prompt.md", file=sys.stderr)
        return 1
    if not files:
        print(f"找不到文件：{args.path}", file=sys.stderr)
        return 1

    issues: list[dict] = []
    for f in files:
        issues.extend(scan_one(f, args.strict))

    errors = sum(1 for i in issues if i["level"] == "error")
    warnings = sum(1 for i in issues if i["level"] == "warning")

    if args.json:
        print(json.dumps({
            "path": str(args.path),
            "mode": "dir" if dir_mode else "file",
            "files": [str(f) for f in files],
            "strict": args.strict,
            "issues": issues,
            "errors": errors,
            "warnings": warnings,
        }, ensure_ascii=False, indent=2))
        return 1 if errors else 0

    print(f"检查：{args.path}（{len(files)} 份提示词）")
    if not issues:
        print("  没有发现问题。")
    for it in issues:
        tag = "错误" if it["level"] == "error" else "提醒"
        print(f"  [{tag}] {Path(it['file']).parent.name}：{it['code']}")
        print(f"        {it['detail']}")
    print(f"  错误 {errors}，提醒 {warnings}")
    if warnings and not args.strict:
        print("  （默认只提醒。要拦下出图，加 --strict）")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
