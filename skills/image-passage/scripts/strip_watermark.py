#!/usr/bin/env python3
"""处理生成图右下角的「AI生成」角标，并可选裁剪到精确画幅。

    python3 strip_watermark.py <图片或目录> --mode band --start 2 --total 5
    python3 strip_watermark.py <图片或目录> --mode fill
    python3 strip_watermark.py <图片> --dry-run

## 为什么需要这个

本环境的生图工具会在右下角固定加「AI生成 WORKBUDDY」角标。这类图不能直接
发布，而 `references/prompt-recipes.md` 第 8 层本来就把水印列为禁止项——提示词
管不住它，只能事后处理。

## 三种模式，按底面选

| 模式 | 做法 | 适用 | 实测结论 |
|---|---|---|---|
| `band` | 整条底栏覆盖，可选把页码放进底栏 | **实拍图、任意底面** | **唯一无副作用的做法**。只遮挡、不伪造像素 |
| `fill` | 局部用背景中位色填充 | 纯色／低纹理底面（信息卡、PPT 风） | 信息卡上完美；实拍图上会留一块色差明显的矩形 |
| `texture` | 左侧同高条带拉伸填充 | 仅纹理极弱、无方向性的底面 | 木地板、织物上会留下错位斑，**比留着角标更明显** |

**不要用 inpaint 处理实拍图。** 实测三种（精确笔画遮罩＋TELEA、NS、五页中位数
遮罩＋纹理迁移）都会把有方向性的纹理糊成一块平板。规则见
`references/page-generation.md` §3.1。

**不要裁画幅（`crop` 模式已移除）。** 裁掉底部一条会把 3:4 变成接近 1.27，
平台会二次裁切。`--ratio` 只用于把整图居中微调到目标比例，不用于去角标。

## 定位方式

逐个图自动探测：从右下角向内扫，找第一块**与左下角背景色不同、且连通**的
浅色像素团。角标是白/浅灰半透明字，在米色底上差异小，所以阈值取 10~48，并用
连通性排除正文与深色箭头。

判不准时**不动原图**，原样输出并报 `SKIP`，由人去看——宁可留角标，也不误伤正文。
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    print("错误：需要 Pillow：pip install pillow", file=sys.stderr)
    sys.exit(2)

# 角标通常在这个范围内：右下角 22% 宽 × 8% 高。
# 范围必须收得比角标本身略大、比正文小——放宽到 24%×10% 时，深色地板纹理
# 会被算进墨迹，探测框从 142×85 涨到 264×150，底栏跟着切掉半条画面。
CORNER_W = 0.22
CORNER_H = 0.08
# 角标是**浅色半透明字**，比周围**更亮**；正文、图形是深色。
# 只认「亮于背景」＋差值落在 10~48 区间，才不会把箭头、地板缝算进来。
DIFF_LO = 10
DIFF_HI = 48
# 一行里至少这么多像素才算有效墨迹，用来排除噪点
MIN_RUN = 4
# 一行里至少这么多段断续墨迹才算「文字行」。角标由字母笔画组成，天然断续；
# 地板亮带、柜面高光是连续的。
MIN_RUNS = 3
# 底栏上沿在角标顶边上留的余量：像素太少会露出半截白字
BAND_MARGIN = 7
# 允许 --band-top 比自动检测的顶边再往上多少像素。检测框对实拍图有正偏差
# （木纹断续，会被当成笔画），所以留一点容差；超过这个量就是往上盖正文了。
BAND_TOL = 60


def _bg_rgb(img: "Image.Image", top: bool = False) -> tuple[int, int, int]:
    """取背景色（RGB 中位色）。

    `top=True` 取左上角——顶部文字区的底色；否则取左下角。
    用中位色而不是单点采样：背景可能有轻微渐变或噪点。
    """
    w, h = img.size
    box = (img.crop((0, int(h * 0.93), int(w * 0.10), int(h * 0.99))) if not top
           else img.crop((5, 5, 60, 25))).convert("RGB")
    data = box.get_flattened_data() if hasattr(box, "get_flattened_data") else list(box.getdata())
    rs = sorted(p[0] for p in data)
    gs = sorted(p[1] for p in data)
    bs = sorted(p[2] for p in data)
    m = len(rs) // 2
    return (rs[m], gs[m], bs[m])


def find_corner(img: "Image.Image") -> tuple[int, int, int, int] | None:
    """在右下角找角标的包围盒。找不到返回 None。

    只认**浅色**墨迹（与背景差在 DIFF_LO~DIFF_HI 之间），且必须贴着底边。
    深色内容（正文、图形、彩色线条）一律不算，否则会把正文当成角标盖掉。
    """
    w, h = img.size
    g = img.convert("L")
    bg = _bg_gray(img)
    px = g.load()

    x0 = int(w * (1 - CORNER_W))
    y0 = int(h * (1 - CORNER_H))

    rows: list[tuple[int, int, int]] = []  # (y, xmin, xmax)
    for y in range(y0, h):
        xs = [
            x for x in range(x0, w)
            if DIFF_LO < px[x, y] - bg < DIFF_HI   # 只认「更亮」，深色地板/正文不算
        ]
        if len(xs) < MIN_RUN:
            continue
        # 角标是两行文字，一行里必然有多段断续墨迹；地板亮带、墙面高光是连续的，
        # 段数很少。不加这一条时探测框会从 142×85 涨到 242×122，底栏多切一条画面。
        runs = 1 + sum(1 for a, b in zip(xs, xs[1:]) if b - a > 1)
        if runs >= MIN_RUNS:
            rows.append((y, min(xs), max(xs)))

    if not rows:
        return None

    # 角标必须连着底边（最后 3% 内有墨迹），否则可能是正文
    if rows[-1][0] < h - int(h * 0.03):
        return None

    # 从底边往上取**连续**的行，遇到断档就停——角标是一整块，
    # 上方若有零星浅色噪点不能把范围拉高。
    ys = [rows[-1][0]]
    for r in reversed(rows[:-1]):
        if ys[-1] - r[0] <= 12:
            ys.append(r[0])
        else:
            break

    xmin = min(r[1] for r in rows if r[0] in ys)
    xmax = max(r[2] for r in rows if r[0] in ys)
    pad = 6
    return (max(0, xmin - pad), max(0, min(ys) - pad), min(w, xmax + pad + 1), min(h, max(ys) + pad + 1))


def _bg_gray(img: "Image.Image") -> int:
    """取左下角区域的灰度中位数当背景。"""
    w, h = img.size
    box = img.crop((0, int(h * 0.93), int(w * 0.10), int(h * 0.99))).convert("L")
    px = sorted(box.get_flattened_data() if hasattr(box, "get_flattened_data") else list(box.getdata()))
    return px[len(px) // 2]


def photo_bottom(img: "Image.Image") -> int:
    """照片区底边：从下往上找第一行有明显内容的行。

    末页照片常常不到底（下方本来就是空白），底栏的顶部必须提到照片底边，
    否则会在照片与底栏之间露出一条白缝。
    """
    g = img.convert("L")
    w, h = g.size
    px = g.load()
    for y in range(h - 1, -1, -1):
        row = [px[x, y] for x in range(0, w, 7)]
        lo, hi = min(row), max(row)
        if hi - lo > 8:
            return y
    return h - 1


def _band(img: "Image.Image", top: int, color: tuple[int, int, int],
          page_no: int | None, total: int | None) -> "Image.Image":
    """整条底栏覆盖，可选在右下角写页码。"""
    from PIL import ImageDraw, ImageFont

    w, h = img.size
    out = img.copy()
    d = ImageDraw.Draw(out)
    d.rectangle([0, top, w, h], fill=color)

    if page_no and total:
        label = f"{page_no} / {total}"
        size = max(22, int(h * 0.024))
        font = None
        for path in ("C:/Windows/Fonts/msyh.ttc", "/System/Library/Fonts/PingFang.ttc",
                     "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"):
            if Path(path).is_file():
                try:
                    font = ImageFont.truetype(path, size)
                except OSError:
                    continue
                break
        if font is None:
            font = ImageFont.load_default()
        # 页码用暖灰，不抢画面；位置在底栏垂直居中、右侧留边距
        muted = tuple(max(0, c - 92) for c in color)
        tb = d.textbbox((0, 0), label, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        d.text((w - 52 - tw, top + (h - top) // 2 - th // 2 - tb[1]), label, font=font, fill=muted)
    return out


def _patch_from_neighbors(out: "Image.Image", rect: tuple[int, int, int, int]) -> None:
    """用左侧相邻条带拉伸填充。

    **只在纹理极弱、无方向性时可用**。木地板、织物这类有走向的底面上，
    拉伸会把纹理扭成错位斑——实测比留着角标更显眼。实拍图请用 `band`。
    """
    from PIL import ImageFilter

    x0, y0, x1, y1 = rect
    pw, ph = x1 - x0, y1 - y0
    if pw <= 0 or ph <= 0:
        return
    sw = max(8, pw // 2)
    sx0 = max(0, x0 - sw)
    strip = out.crop((sx0, y0, x0, y1))
    if strip.width < 4:
        return
    patch = strip.resize((pw, ph), Image.LANCZOS)
    patch = patch.filter(ImageFilter.GaussianBlur(radius=2.0))
    out.paste(patch, (x0, y0))


def crop_ratio(img: "Image.Image", ratio: tuple[int, int]) -> "Image.Image":
    """按目标宽高比居中裁剪，不缩放。用于整图微调比例，不用于去角标。"""
    rw, rh = ratio
    target = rh / rw
    w, h = img.size
    cur = h / w
    if abs(cur - target) < 0.005:
        return img
    if cur > target:
        new_h = int(round(w * target))
        top = (h - new_h) // 2
        return img.crop((0, top, w, top + new_h))
    new_w = int(round(h / target))
    left = (w - new_w) // 2
    return img.crop((left, 0, left + new_w, h))


def parse_ratio(s: str) -> tuple[int, int]:
    a, b = s.split(":")
    return int(a), int(b)


def process(src: Path, out_dir: Path, ratio: tuple[int, int] | None, margin: int,
            mode: str = "band", page_no: int | None = None,
            total: int | None = None, band_top: int | None = None) -> str:
    """处理单张。`mode` 见模块文档的对照表。

    `band_top` 显式指定底栏上沿时，会校验它确实高于检测到的角标顶边；
    同一套图应传同一个值，否则各页底栏高矮不一，观感会散。
    """
    img = Image.open(src)
    box = find_corner(img)
    if box is None:
        # 未识别到角标时原样输出。就地运行时 dst 就是 src 本身，
        # 此时**不能** copy2——Windows 上会因源文件被 PIL 打开而 PermissionError，
        # 而「近白底探测不到」恰恰是最常见的情况（2026-12-08 实测）。
        img.close()
        dst = out_dir / src.name
        if dst.resolve() != src.resolve():
            shutil.copy2(src, dst)
        return f"SKIP（未识别到角标，原样输出） {src.name}"

    x0, y0, x1, y1 = box

    if mode == "band":
        if band_top is not None:
            # 探测框对实拍图会有正偏差（地板木纹本身就断续，会被当成笔画），
            # 所以允许 band-top 比检测顶边低一点；但低太多就是往上盖正文了。
            if band_top < y0 - BAND_TOL:
                return (f"SKIP（--band-top {band_top} 比检测到的角标顶边 {y0} 高 {y0 - band_top}px，"
                        f"可能盖住正文；如确认无正文，调大 --band-tol） {src.name}")
            if band_top > y1 - 20:
                return f"SKIP（--band-top {band_top} 太低，盖不住角标） {src.name}"
            top = band_top
        else:
            top = max(0, y0 - BAND_MARGIN)
        pb = photo_bottom(img)
        # 照片本来就没到底时，底栏随照片底边上提，避免露出白缝
        if pb < top - 2:
            top = pb + 1
        out = _band(img, top, _bg_rgb(img, top=True), page_no, total)
        detail = f"底栏覆盖 y≥{top}（角标框 {x1-x0}×{y1-y0}px，检测顶边 {y0}）"
        if page_no and total:
            detail += f"，页码 {page_no} / {total}"
    else:
        out = img.copy()
        rect = (max(0, x0 - margin), max(0, y0 - margin),
                min(img.size[0], x1 + margin), img.size[1])
        if mode == "texture":
            _patch_from_neighbors(out, rect)
            detail = f"条带拉伸 {rect[2]-rect[0]}×{rect[3]-rect[1]}px（仅限弱纹理底面）"
        else:
            from PIL import ImageDraw
            ImageDraw.Draw(out).rectangle(rect, fill=_bg_rgb(img))
            detail = f"纯色填充 {rect[2]-rect[0]}×{rect[3]-rect[1]}px（仅限纯色底面）"

    if ratio:
        out = crop_ratio(out, ratio)
        detail += "，并裁到目标比例"

    dst = out_dir / (src.stem + ".png")
    if dst.resolve() == src.resolve():
        # 就地覆盖时同理：先写临时文件，关掉源文件句柄再替换，
        # 否则 Windows 上会 PermissionError（同 SKIP 分支）。
        tmp = dst.with_name(dst.stem + ".tmp.png")
        out.save(tmp)
        img.close()
        tmp.replace(dst)
    else:
        out.save(dst)
    return f"OK {detail} → {dst.name}（{out.size[0]}×{out.size[1]}）"


def main() -> int:
    ap = argparse.ArgumentParser(description="处理生成图右下角的 AI 角标")
    ap.add_argument("target", help="图片文件或目录")
    ap.add_argument("--out-dir", type=Path, help="输出目录，默认与源同目录")
    ap.add_argument("--mode", choices=["band", "fill", "texture"], default="band",
                    help="band=底栏覆盖（实拍图唯一推荐）；fill=纯色填充（信息卡）；"
                         "texture=条带拉伸（仅在弱纹理底面试过再用）")
    ap.add_argument("--start", type=int, default=None,
                    help="band 模式：目录下第一张的页码。按文件名排序依次递增")
    ap.add_argument("--total", type=int, default=None, help="band 模式：总页数")
    ap.add_argument("--band-top", type=int, default=None,
                    help="band 模式：底栏上沿 y 坐标。同一套图传同一个值，各页底栏才一样高；"
                         "不给则按角标自动探测（各页可能略有差异）")
    ap.add_argument("--ratio", help="可选：把整图裁成指定比例，如 3:4", default=None)
    ap.add_argument("--margin", type=int, default=8, help="fill/texture 模式：角标外扩像素，默认 8")
    ap.add_argument("--dry-run", action="store_true", help="只报告角标位置，不写文件")
    args = ap.parse_args()

    t = Path(args.target)
    files = sorted(t.glob("*.png")) + sorted(t.glob("*.jpg")) if t.is_dir() else [t]
    files = [f for f in files if not f.name.startswith(("v", "_"))]
    if not files:
        print("错误：没有可处理的图片", file=sys.stderr)
        return 1

    out_dir = args.out_dir or (t if t.is_dir() else t.parent)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.dry_run:
        for f in files:
            box = find_corner(Image.open(f))
            print(f"{f.name}: {'角标 ' + str(box) if box else '未识别到角标'}")
        return 0

    ratio = parse_ratio(args.ratio) if args.ratio else None
    ok = skip = 0
    for i, f in enumerate(files):
        page_no = (args.start + i) if args.start and args.total else None
        msg = process(f, out_dir, ratio, args.margin, args.mode, page_no,
                      args.total, args.band_top)
        print(msg)
        if msg.startswith("OK"):
            ok += 1
        else:
            skip += 1

    print(f"\n完成：处理 {ok}，跳过 {skip}")
    if args.mode != "band" and ok:
        print("提示：fill / texture 在实拍图上会留下可见补丁；底栏覆盖用 --mode band。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
