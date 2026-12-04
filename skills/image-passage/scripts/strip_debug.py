#!/usr/bin/env python3
"""生成不含调试代码的发布版，并可验证剥离后行为一致。

    python3 strip_debug.py --all --out dist
    python3 strip_debug.py --verify --record <note-*.md> --analysis <note-analysis.md>

剥离规则：删掉源码里成对的标记块（含标记行本身）

    # >>> TRACE-BEGIN
    ...
    # <<< TRACE-END

`--all` 会把受影响的脚本写进 ``dist/``，并**不复制** ``_trace.py``。
`--verify` 在临时目录里剥一份，与原脚本对同一份输入各跑一次，比较 stdout 与退出码；
再确认剥离版里没有 ``_trace`` 字样、且 ``--trace`` 开关已不存在。任一不符即判失败。

只依赖标准库。退出码：0 表示全部通过，1 表示有失败。
"""
from __future__ import annotations

import argparse
import filecmp
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"

BEGIN = "# >>> TRACE-BEGIN"
END = "# <<< TRACE-END"

# 需要剥离的脚本，以及是否依赖 _trace.py
TARGETS = ["check_note_record.py", "check_note_analysis.py"]
DEV_ONLY = ["_trace.py"]


def strip_text(text: str) -> str:
    """删掉所有标记块，返回剥离后的文本。"""
    out: list[str] = []
    inside = False
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if s.startswith(BEGIN):
            inside = True
            continue
        if s.startswith(END):
            inside = False
            continue
        if not inside:
            out.append(line)
    return "".join(out)


def strip_file(src: Path, dst: Path) -> tuple[int, int]:
    """剥离单个文件，返回 (删掉的行数, 剩余标记数)。"""
    text = src.read_text(encoding="utf-8")
    new = strip_text(text)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(new, encoding="utf-8")
    removed = len(text.splitlines()) - len(new.splitlines())
    leftover = sum(1 for l in new.splitlines() if "TRACE-" in l)
    return removed, leftover


def residue(path: Path) -> list[str]:
    """发布版里不该出现的东西。"""
    text = path.read_text(encoding="utf-8")
    hits = []
    for needle in ("_trace", "TRACE-BEGIN", "TRACE-END", "IMAGE_PASSAGE_DEBUG", "--trace"):
        if needle in text:
            hits.append(needle)
    return hits


def run(script: Path, args: list[str], cwd: Path, env_extra: dict[str, str] | None = None):
    env = dict(os.environ)
    env.pop("IMAGE_PASSAGE_DEBUG", None)
    if env_extra:
        env.update(env_extra)
    p = subprocess.run(
        [sys.executable, str(script)] + args,
        cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", env=env,
    )
    return p.returncode, p.stdout, p.stderr


def cmd_all(out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"剥离到：{out_dir}")
    for name in TARGETS:
        src = SCRIPTS_DIR / name
        if not src.exists():
            print(f"  跳过（不存在）：{name}")
            continue
        removed, leftover = strip_file(src, out_dir / name)
        print(f"  {name:26} 删 {removed:>3} 行　残留标记 {leftover}")
    # 发布版不带 _trace.py
    for name in DEV_ONLY:
        stale = out_dir / name
        if stale.exists():
            stale.unlink()
            print(f"  已移除：{name}")
    # 其余脚本原样复制，保证 dist 是完整可跑的目录
    for src in sorted(SCRIPTS_DIR.glob("*.py")):
        if src.name in TARGETS or src.name in DEV_ONLY:
            continue
        shutil.copy2(src, out_dir / src.name)
        print(f"  原样复制：{src.name}")
    print(f"\n完成。发布版目录里不含 {', '.join(DEV_ONLY)}。")
    return 0


def cmd_verify(record: Path, analysis: Path | None) -> int:
    fails: list[str] = []
    tmp = Path(tempfile.mkdtemp(prefix="ip-strip-"))
    try:
        dist = tmp / "dist"
        dist.mkdir()
        print(f"临时剥离目录：{dist}")

        stripped = {}
        for name in TARGETS:
            src = SCRIPTS_DIR / name
            if not src.exists():
                continue
            removed, leftover = strip_file(src, dist / name)
            stripped[name] = dist / name
            print(f"  {name:26} 删 {removed:>3} 行　残留标记 {leftover}")
            if leftover:
                fails.append(f"{name} 剥离后仍有标记残留")

        # 1) 残留检查
        for name, path in stripped.items():
            hits = residue(path)
            if hits:
                fails.append(f"{name} 发布版含调试字样：{', '.join(hits)}")
            else:
                print(f"  ✓ {name} 无调试字样")

        # 2) 复制其余依赖（不复制 _trace.py）
        for src in sorted(SCRIPTS_DIR.glob("*.py")):
            if src.name in stripped or src.name in DEV_ONLY:
                continue
            shutil.copy2(src, dist / src.name)

        # 3) 行为一致：契约层
        if "check_note_record.py" in stripped and record.exists():
            a = run(SCRIPTS_DIR / "check_note_record.py", [str(record)], Path.cwd())
            b = run(stripped["check_note_record.py"], [str(record)], Path.cwd())
            same = (a[0] == b[0] and a[1] == b[1])
            print(f"  {'✓' if same else '✗'} 契约层 stdout/退出码一致（{a[0]} vs {b[0]}）")
            if not same:
                fails.append("契约层剥离前后输出不一致")

            # 4) --trace 开关应已消失
            c = run(stripped["check_note_record.py"], [str(record), "--trace"], Path.cwd())
            gone = c[0] != 0 and "unrecognized arguments" in c[2]
            print(f"  {'✓' if gone else '✗'} 发布版不再接受 --trace")
            if not gone:
                fails.append("发布版仍接受 --trace")

            # 5) 发布版不得产生 _trace 目录
            probe = tmp / "probe"
            probe.mkdir()
            run(stripped["check_note_record.py"], [str(record)], probe)
            made = (probe / "_trace").exists()
            print(f"  {'✗' if made else '✓'} 发布版不生成 _trace/")
            if made:
                fails.append("发布版运行后仍生成 _trace/")

        # 6) 行为一致：分析层
        if "check_note_analysis.py" in stripped and analysis and record.exists() and analysis.exists():
            args = [str(analysis), "--record", str(record)]
            a = run(SCRIPTS_DIR / "check_note_analysis.py", args, Path.cwd())
            b = run(stripped["check_note_analysis.py"], args, Path.cwd())
            same = (a[0] == b[0] and a[1] == b[1])
            print(f"  {'✓' if same else '✗'} 分析层 stdout/退出码一致（{a[0]} vs {b[0]}）")
            if not same:
                fails.append("分析层剥离前后输出不一致")

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if fails:
        print(f"未通过（{len(fails)} 项）：")
        for f in fails:
            print(f"  - {f}")
        return 1
    print("全部通过：发布版不含调试代码，行为与原版一致。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="剥离调试代码，生成/验证发布版")
    ap.add_argument("--all", action="store_true", help="剥离所有目标脚本到 --out 目录")
    ap.add_argument("--out", type=Path, default=SKILL_DIR / "dist", help="发布版输出目录（默认 dist/）")
    ap.add_argument("--verify", action="store_true", help="在临时目录验证剥离后行为一致")
    ap.add_argument("--record", type=Path, help="验证用的 note-*.md")
    ap.add_argument("--analysis", type=Path, help="验证用的 note-analysis.md")
    args = ap.parse_args()

    if args.verify:
        if not args.record:
            ap.error("--verify 需要 --record")
        return cmd_verify(args.record, args.analysis)
    if args.all:
        return cmd_all(args.out)
    ap.error("需要 --all 或 --verify")


if __name__ == "__main__":
    sys.exit(main())
