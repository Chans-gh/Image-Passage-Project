#!/usr/bin/env python3
"""工作区与项目管理。

    python3 workspace.py init                     # 建立 image-passage-work/ 和 profile.md
    python3 workspace.py new <项目名> [--platform xiaohongshu|wechat-tietu|both]
    python3 workspace.py page <项目名> P03
    python3 workspace.py adopt <项目名> P03 v2 --qa pass
                                                  # 记录采用版本并复制到 final/
                                                  # --qa 必填：pass / pass-script-only / unchecked
    python3 workspace.py block <项目名> P03 "原因"  # 记为待处理
    python3 workspace.py status <项目名> [--strict]  # 进度、质检分布与一致性检查
    python3 workspace.py gate <项目名> [--allow-legacy]  # 交付前总检，未看图即不可交付
    python3 workspace.py list

只依赖 Python 标准库。工作区位置：$IMAGE_PASSAGE_WORKDIR 或 ./image-passage-work
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ASSETS_DIR, TEMPLATES_DIR, die, load_json, workdir  # noqa: E402

PAGE_RE = re.compile(r"^P(\d{1,3})$", re.I)

QA_VISUAL = ("pass", "visual")
QA_SCRIPT = ("pass-script-only", "script+ocr", "script")


def qa_kind(qa: str | None) -> str:
    """把历史遗留的 qa 写法归一：visual / script / unchecked / missing。"""
    if qa in QA_VISUAL:
        return "visual"
    if qa in QA_SCRIPT:
        return "script"
    if qa == "unchecked":
        return "unchecked"
    return "missing"


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def norm_page(page: str) -> str:
    m = PAGE_RE.match(page.strip())
    if not m:
        die(f"页码格式应为 P01、P2 这样的形式：{page}")
    return f"P{int(m.group(1)):02d}"


def safe_name(name: str) -> str:
    name = name.strip()
    if not name or any(c in name for c in '/\\:*?"<>|') or name.startswith("."):
        die(f"项目名不能为空，也不能包含 / \\ : * ? \" < > | 或以 . 开头：{name}")
    return name


def fill(text: str, **values: str) -> str:
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def read_state(project: Path) -> dict:
    path = project / "state.json"
    if not path.is_file():
        die(f"找不到 {path}，请先运行 new")
    return json.loads(path.read_text(encoding="utf-8"))


def write_state(project: Path, state: dict, event: str | None = None) -> None:
    state["updated"] = now()
    if event:
        state.setdefault("log", []).append({"at": state["updated"], "event": event})
    (project / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def project_dir(name: str) -> Path:
    path = workdir() / safe_name(name)
    if not path.is_dir():
        die(f"项目不存在：{path}")
    return path


def cmd_init(args: argparse.Namespace) -> None:
    wd = workdir()
    for sub in ["_assets/characters", "_assets/style-refs", "_assets/library"]:
        (wd / sub).mkdir(parents=True, exist_ok=True)
    profile = wd / "profile.md"
    if profile.exists() and not args.force:
        print(f"已存在，未覆盖：{profile}")
    else:
        text = fill((TEMPLATES_DIR / "profile.md").read_text(encoding="utf-8"), DATE=now()[:10])
        profile.write_text(text, encoding="utf-8")
        print(f"已创建：{profile}")
    print(f"工作区：{wd}")


def cmd_new(args: argparse.Namespace) -> None:
    wd = workdir()
    if not (wd / "profile.md").exists():
        cmd_init(argparse.Namespace(force=False))
    name = safe_name(args.name)
    project = wd / name
    if project.exists() and not args.force:
        die(f"项目已存在：{project}（继续已有项目请用 status）")
    for sub in ["inputs", "pages", "final"]:
        (project / sub).mkdir(parents=True, exist_ok=True)
    values = dict(PROJECT=name, DATE=now()[:10], PLATFORM=args.platform)
    for tpl in ["plan.md", "inputs.md", "copy.md", "style-lock.md"]:
        target = project / tpl
        if not target.exists() or args.force:
            target.write_text(fill((TEMPLATES_DIR / tpl).read_text(encoding="utf-8"), **values), encoding="utf-8")
    state = json.loads(fill((TEMPLATES_DIR / "state.json").read_text(encoding="utf-8"), **values))
    state["created"] = now()
    write_state(project, state, "项目创建")
    print(f"已创建项目：{project}")


def cmd_page(args: argparse.Namespace) -> None:
    project = project_dir(args.name)
    page = norm_page(args.page)
    pdir = project / "pages" / page
    pdir.mkdir(parents=True, exist_ok=True)
    state = read_state(project)
    total = state.get("config", {}).get("pages_total") or "N"
    spec = pdir / "spec.md"
    if not spec.exists():
        spec.write_text(fill((TEMPLATES_DIR / "spec.md").read_text(encoding="utf-8"),
                             PAGE=page, NUM=str(int(page[1:])), TOTAL=str(total)), encoding="utf-8")
    qa = pdir / "qa.md"
    if not qa.exists():
        tpl = TEMPLATES_DIR / "qa.md"
        if not tpl.is_file():
            die(f"缺少质检模板 {tpl}：技能目录不完整，请补齐 templates/qa.md 后重试")
        stamp = now()
        qa.write_text(fill(tpl.read_text(encoding="utf-8"),
                           PAGE=page, NUM=str(int(page[1:])), TOTAL=str(total),
                           DATE=stamp[:10], TIME=stamp[11:16]), encoding="utf-8")
    entry = state.setdefault("pages", {}).setdefault(page, {})
    entry.setdefault("status", "todo")
    entry.setdefault("versions", [])
    entry.setdefault("adopted", None)
    entry.setdefault("attempts", 0)
    write_state(project, state, f"{page} 建立规格单")
    print(f"已准备：{pdir}")


def cmd_adopt(args: argparse.Namespace) -> None:
    project = project_dir(args.name)
    page = norm_page(args.page)
    version = args.version if args.version.startswith("v") else "v" + args.version
    src = project / "pages" / page / f"{version}.png"
    if not src.is_file():
        die(f"找不到 {src}")
    state = read_state(project)
    qa_mode = (state.get("render") or {}).get("qa_mode")
    if args.qa is None:
        die("缺 --qa：逐页看过图传 --qa pass；只跑了脚本传 --qa pass-script-only；没看图传 --qa unchecked")
    if args.qa in ("pass", "visual") and qa_mode != "visual":
        die(f"本轮 qa_mode={qa_mode or '未设置'}，不是 visual，不能标 pass。"
            "请传 --qa pass-script-only（只跑了脚本）或 --qa unchecked（没看图）")
    qa_value = "pass" if args.qa in ("pass", "visual") else args.qa
    entry = state.setdefault("pages", {}).setdefault(page, {"versions": []})
    if version not in entry.setdefault("versions", []):
        entry["versions"].append(version)
    entry["adopted"] = version
    entry["status"] = "done"
    entry["qa"] = qa_value
    entry["qa_checked_at"] = now()
    entry.pop("blocked_reason", None)
    shutil.copy(src, project / "final" / f"{page}.png")
    write_state(project, state, f"{page} 采用 {version}（质检：{qa_value}）")
    print(f"{page} 采用 {version} → final/{page}.png（qa：{qa_value}）")
    if qa_value != "pass":
        print("提醒：本页未经视觉检查，交付前需逐张人工抽查，报告里注明「未经视觉检查」")


def cmd_block(args: argparse.Namespace) -> None:
    project = project_dir(args.name)
    page = norm_page(args.page)
    state = read_state(project)
    entry = state.setdefault("pages", {}).setdefault(page, {"versions": []})
    entry["status"] = "blocked"
    entry["blocked_reason"] = args.reason
    write_state(project, state, f"{page} 待处理：{args.reason}")
    print(f"{page} 已记为待处理：{args.reason}")


def cmd_state(args: argparse.Namespace) -> None:
    """写 state.json 里的一个字段，并同步 updated 与 log。

    确认、锁定、同步这类状态变更（plan.confirmed_version、render.locked、anchors.P1、
    copy.*）都走这里。直接改 JSON 会让 updated 和 log 漏记这次改动。
    值先按 JSON 解析，失败就按字符串写入（`true` → 布尔，`off` → 字符串）。
    """
    project = project_dir(args.name)
    state = read_state(project)
    try:
        value = json.loads(args.value)
    except json.JSONDecodeError:
        value = args.value
    keys = args.key.split(".")
    node = state
    for k in keys[:-1]:
        nxt = node.setdefault(k, {})
        if not isinstance(nxt, dict):
            die(f"{args.key} 的中间层「{k}」不是对象")
        node = nxt
    node[keys[-1]] = value
    shown = json.dumps(value, ensure_ascii=False)
    write_state(project, state, args.event or f"{args.key} = {shown}")
    print(f"{args.key} = {shown}")


def cmd_status(args: argparse.Namespace) -> None:
    project = project_dir(args.name)
    state = read_state(project)
    cfg = state.get("config", {})
    render = state.get("render", {})
    plan = state.get("plan", {})
    total = cfg.get("pages_total")
    pages = state.get("pages", {})
    issues: list[str] = []

    print(f"项目：{state.get('project')}  平台：{state.get('platform')}  范围：{state.get('scope')}")
    print(f"渲染：{render.get('mode') or '未定'}{'（已锁定）' if render.get('locked') else ''}"
          f"  生图：{render.get('capabilities', {}).get('generate')}  看图：{render.get('capabilities', {}).get('see')}")
    print(f"策划：v{plan.get('version', 0)}  确认：{plan.get('confirmed_version') or '未确认'}"
          f"（{plan.get('confirmed_by') or '-'}）")
    p1 = state.get("anchors", {}).get("P1", {})
    print(f"P1：{p1.get('version') or '未采用'}（{p1.get('status') or '-'}）  共 {total or '?'} 页")

    expected = [f"P{i:02d}" for i in range(1, int(total) + 1)] if isinstance(total, int) and total > 0 else sorted(pages)
    counts = {"done": 0, "blocked": 0, "todo": 0}
    qa_counts = {"visual": 0, "script": 0, "unchecked": 0, "missing": 0}
    unverified: list[str] = []
    for page in expected:
        entry = pages.get(page)
        if not entry:
            print(f"  {page}  未开始")
            counts["todo"] += 1
            continue
        status = entry.get("status", "todo")
        adopted = entry.get("adopted")
        qa = entry.get("qa")
        kind = qa_kind(qa)
        extra = f"  原因：{entry['blocked_reason']}" if status == "blocked" else ""
        print(f"  {page}  {status:<8} 采用：{adopted or '-'}"
              f"  版本：{','.join(entry.get('versions', [])) or '-'}"
              f"  qa：{qa or '-'}{extra}")
        counts["done" if status == "done" else "blocked" if status == "blocked" else "todo"] += 1
        if status == "done":
            if kind == "visual":
                qa_counts["visual"] += 1
            elif kind == "script":
                qa_counts["script"] += 1
                unverified.append(page)
            elif kind == "unchecked":
                qa_counts["unchecked"] += 1
                unverified.append(page)
            else:
                qa_counts["missing"] += 1
                unverified.append(page)
            if not adopted or not (project / "pages" / page / f"{adopted}.png").is_file():
                issues.append(f"{page} 标为完成，但采用版本文件不存在")
            if not (project / "final" / f"{page}.png").is_file():
                issues.append(f"{page} 标为完成，但 final/{page}.png 不存在")
    platforms = load_json(ASSETS_DIR / "platforms.json")
    for key in (["xiaohongshu", "wechat-tietu"] if state.get("platform") == "both" else [state.get("platform")]):
        limit = platforms.get(key or "", {}).get("max_images")
        if isinstance(total, int) and limit and total > limit:
            issues.append(f"共 {total} 页，超过{platforms[key]['name']}图片上限 {limit} 张")
    extra_final = sorted(p.stem for p in (project / "final").glob("P*.png") if p.stem not in expected)
    if extra_final:
        issues.append("final/ 中有策划之外的页：" + ", ".join(extra_final))
    copy = (project / "copy.md").read_text(encoding="utf-8") if (project / "copy.md").exists() else ""
    if "{{" in copy or not re.search(r"^## 标题\s*\n\s*\S", copy, re.M):
        issues.append("copy.md 尚未填写标题")
    print(f"完成 {counts['done']} · 待处理 {counts['blocked']} · 未完成 {counts['todo']}")
    print(f"质检：visual {qa_counts['visual']} ｜ 仅脚本 {qa_counts['script']} ｜ "
          f"未看图 {qa_counts['unchecked']} ｜ 缺记录 {qa_counts['missing']}")
    if unverified:
        print(f"⚠ {len(unverified)} 页未经视觉检查：{', '.join(unverified)}"
              " —— 发布前必须逐张人工抽查（标题、正文逐字、序号、页码、多余文字）")
    if issues:
        print("需要注意：")
        for item in issues:
            print("  - " + item)
    if getattr(args, "strict", False) and unverified:
        sys.exit(2)
    sys.exit(0)


MANUAL_CHECK_HINT = "标题、正文逐字、序号、页码、多余文字"


def qa_evidence(page_dir: Path) -> tuple[bool, str]:
    """qa.md 里是否留下了可核验的看图证据。

    只认这一行：`- 看图：是｜<看到什么>`；`- 看图：否` 或空描述都不算。
    校验的是「有没有证据」，不判断描述写得好不好。
    """
    path = page_dir / "qa.md"
    if not path.is_file():
        return False, "缺少 qa.md"
    text = re.sub(r"(?s)<!--.*?-->", "", path.read_text(encoding="utf-8"))
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("- 看图："):
            continue
        rest = line[len("- 看图："):].strip()
        if rest.startswith("否"):
            return False, "qa.md 记录为未看图"
        if not rest.startswith("是"):
            return False, "「看图：」只能写「是」或「否」"
        parts = re.split(r"[｜|]", rest, maxsplit=1)
        if len(parts) < 2 or len(parts[1].strip()) < 4:
            return False, "「看图：是」缺少看图返回描述"
        return True, ""
    return False, "qa.md 缺少「看图：」行"


def cmd_gate(args: argparse.Namespace) -> None:
    """交付前总检：未看图、无证据、页数不齐都不许交付。"""
    project = project_dir(args.name)
    state = read_state(project)
    render = state.get("render") or {}
    qa_mode = render.get("qa_mode")
    total = (state.get("config") or {}).get("pages_total")
    pages = state.get("pages") or {}
    errors: list[str] = []
    warnings: list[str] = []

    finals = sorted(p.stem for p in (project / "final").glob("P*.png"))
    if not isinstance(total, int) or total <= 0:
        message = "config.pages_total 未设置，无法核对页数"
        if args.allow_legacy:
            warnings.append(message)
            total = max(len(finals), len(pages))
        else:
            errors.append(message)
            total = 0
    expected = [f"P{i:02d}" for i in range(1, total + 1)]
    for page in [p for p in expected if p not in finals]:
        errors.append(f"{page} 缺少 final/{page}.png")
    for page in [p for p in finals if p not in expected]:
        errors.append(f"final/ 中有策划之外的页：{page}")

    stats = {"visual": 0, "script": 0, "unchecked": 0}
    need_manual: list[str] = []
    for page in expected:
        entry = pages.get(page) or {}
        status = entry.get("status")
        if status != "done":
            errors.append(f"{page} 未完成（{status or 'todo'}）")
            continue
        qa = entry.get("qa")
        kind = qa_kind(qa)
        legacy = args.allow_legacy and not entry.get("qa_checked_at")
        if kind == "visual":
            if qa_mode != "visual":
                message = f"{page} 标为 pass，但本轮 qa_mode={qa_mode or '未设置'}，不是 visual"
                if legacy:
                    warnings.append(message)
                else:
                    errors.append(message)
                need_manual.append(page)
            else:
                ok, why = qa_evidence(project / "pages" / page)
                if ok:
                    stats["visual"] += 1
                else:
                    message = f"{page} 标为 pass，但质检记录不成立：{why}"
                    if legacy:
                        warnings.append(message)
                    else:
                        errors.append(message)
                    need_manual.append(page)
        elif kind == "script":
            stats["script"] += 1
            need_manual.append(page)
        elif kind == "unchecked":
            stats["unchecked"] += 1
            need_manual.append(page)
        else:
            message = f"{page} 缺少 qa 记录，无法确认质检方式"
            if legacy:
                warnings.append(message)
            else:
                errors.append(message)
            need_manual.append(page)

    print(f"交付检查：{state.get('project')}  共 {total} 页  qa_mode={qa_mode or '未设置'}")
    print(f"  final：{len(finals)}/{total} 页" if total else f"  final：{len(finals)} 页（页数未设置）")
    print(f"  质检：visual {stats['visual']} ｜ 仅脚本 {stats['script']} ｜ 未看图 {stats['unchecked']}")
    if need_manual:
        message = f"{len(need_manual)} 页未经视觉检查或缺乏证据：{', '.join(need_manual)}"
        if args.allow_legacy:
            warnings.append(message)
        else:
            errors.append(message)
    for item in warnings:
        print("  ⚠ " + item)
    for item in errors:
        print("  ✗ " + item)
    if need_manual:
        print(f"  需人工抽查：{', '.join(need_manual)}")
        print(f"  逐张核对：{MANUAL_CHECK_HINT}")
    if errors:
        print("结论：不可交付（先处理上面的 ✗）")
        sys.exit(1)
    print("结论：可交付" + ("（有历史告警）" if warnings else ""))
    sys.exit(0)


def cmd_list(_: argparse.Namespace) -> None:
    wd = workdir()
    if not wd.is_dir():
        print(f"工作区不存在：{wd}")
        return
    for state_file in sorted(wd.glob("*/state.json")):
        state = json.loads(state_file.read_text(encoding="utf-8"))
        done = sum(1 for p in state.get("pages", {}).values() if p.get("status") == "done")
        print(f"{state_file.parent.name}  {done}/{state.get('config', {}).get('pages_total') or '?'} 页  "
              f"更新于 {state.get('updated', '')[:16]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Image-Passage 工作区管理")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("--force", action="store_true"); p.set_defaults(func=cmd_init)
    p = sub.add_parser("new"); p.add_argument("name")
    p.add_argument("--platform", default="xiaohongshu", choices=["xiaohongshu", "wechat-tietu", "both"])
    p.add_argument("--force", action="store_true"); p.set_defaults(func=cmd_new)
    p = sub.add_parser("page"); p.add_argument("name"); p.add_argument("page")
    p.set_defaults(func=cmd_page)
    p = sub.add_parser("adopt"); p.add_argument("name"); p.add_argument("page"); p.add_argument("version")
    p.add_argument("--qa", default=None, choices=["pass", "visual", "pass-script-only", "unchecked"],
                   help="必填：pass=逐页看过图；pass-script-only=只跑了脚本；unchecked=没看图")
    p.set_defaults(func=cmd_adopt)
    p = sub.add_parser("block"); p.add_argument("name"); p.add_argument("page"); p.add_argument("reason")
    p.set_defaults(func=cmd_block)
    p = sub.add_parser("state"); p.add_argument("name"); p.add_argument("key"); p.add_argument("value")
    p.add_argument("--event", default=None)
    p.set_defaults(func=cmd_state)
    p = sub.add_parser("status"); p.add_argument("name")
    p.add_argument("--strict", action="store_true", help="有未看图页时退出码 2")
    p.set_defaults(func=cmd_status)
    p = sub.add_parser("gate"); p.add_argument("name")
    p.add_argument("--allow-legacy", action="store_true", help="历史项目缺证据时降级为警告")
    p.set_defaults(func=cmd_gate)
    p = sub.add_parser("list"); p.set_defaults(func=cmd_list)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
