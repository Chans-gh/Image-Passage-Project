#!/usr/bin/env python3
"""工作区与项目管理。

    python3 workspace.py init                     # 建立 image-passage-work/ 和 profile.md
    python3 workspace.py new <项目名> [--platform xiaohongshu|wechat-tietu|both]
                                                  # 只铺 plan.md、inputs.md、state.json
    python3 workspace.py doc <项目名> copy|style-lock|character|note-brief
                                                  # 按需铺其余模板：到那一步再铺，
                                                  # 不提前建空壳（空壳会被读成「这步已做」）
    python3 workspace.py page <项目名> P03 [--allow-no-brief]
                                                  # 建页前检查：参照项目必须已有填完的
                                                  # note-brief.md，否则拒绝（见 references/note-brief.md）
    python3 workspace.py adopt <项目名> P03 v2 --qa pass
                                                  # 记录采用版本并复制到 final/
                                                  # --qa 必填：pass / pass-script-only / unchecked
    python3 workspace.py block <项目名> P03 "原因"  # 记为待处理
    python3 workspace.py prereq <项目名> --scenario wechat-ref
    python3 workspace.py prereq <项目名> --item Q2 --status missing --note "用户说找不到底部栏"
                                                  # 前置条件清单（references/prerequisites.md）
    python3 workspace.py render <项目名> --mode native --generate yes --see yes --reference-support yes
                                                  # 记录渲染路线，并按能力推 qa_mode
                                                  # （见 references/render-routing.md §二）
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
from _common import (  # noqa: E402
    ASSETS_DIR,
    PREREQ_ITEMS,
    PREREQ_PASS,
    PREREQ_RETIRED,
    PREREQ_SCENARIOS,
    PREREQ_STATUS,
    TEMPLATES_DIR,
    die,
    load_json,
    workdir,
)

PAGE_RE = re.compile(r"^P(\d{1,3})$", re.I)

# plan.md「逐页策划」里的页块标题：`### P01｜封面`。页数以它为准，不看 pages/ 目录有几个。
PLAN_BLOCK_RE = re.compile(r"(?m)^###\s+(P\d{2})\b")

QA_VISUAL = ("pass", "visual")
QA_SCRIPT = ("pass-script-only", "script+ocr", "script")


def planned_page_count(project: Path) -> int:
    """从 plan.md 数策划页数。

    为什么用 plan.md 而不用 `pages/` 下的目录数：目录是一边做一边建的。
    策划 5 页、实际只建到 P02 时，按目录数得 2，`gate` 就只核对两页并通过——
    把「少做了 3 页」说成「已经齐了」。plan.md 是页数的出处。
    """
    plan = project / "plan.md"
    if not plan.is_file():
        return 0
    return len(set(PLAN_BLOCK_RE.findall(plan.read_text(encoding="utf-8"))))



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


# 可以按需铺的项目文件（workspace.py doc <项目> <键>）。模板名 → 目标文件名。
# plan.md / inputs.md 由 new 直接铺，不在此表：它们在第一步就要用。
DOC_TEMPLATES = {
    "copy": "copy.md",
    "style-lock": "style-lock.md",
    "character": "character.md",
    "note-brief": "note-brief.md",
}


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
    # 只铺「第一步就要用」的两份。copy.md / style-lock.md 等文件等到真到那一步再铺——
    # 提前铺空壳会让后续会话把「文件存在」读成「这一步已做」（用 workspace.py doc 按需铺）。
    for tpl in ["plan.md", "inputs.md"]:
        target = project / tpl
        if not target.exists() or args.force:
            target.write_text(fill((TEMPLATES_DIR / tpl).read_text(encoding="utf-8"), **values), encoding="utf-8")
    state = json.loads(fill((TEMPLATES_DIR / "state.json").read_text(encoding="utf-8"), **values))
    state["created"] = now()
    pages = getattr(args, "pages", None)
    if pages:
        # 用户开口就说了页数时直接记下，省掉后面再 `state config.pages_total` 一步
        state["config"]["pages_total"] = int(pages)
    write_state(project, state, "项目创建")
    print(f"已创建项目：{project}")
    print("已铺：plan.md、inputs.md")
    print("其余文件到那一步再铺，不要提前建空壳：")
    print(f"  python3 scripts/workspace.py doc {name} copy        # 写文案时")
    print(f"  python3 scripts/workspace.py doc {name} style-lock  # P1 确认、锁风格时")
    if not pages:
        print("页数：未设置。策划定了页数后写一次："
              f"python3 scripts/workspace.py state {name} config.pages_total <页数>"
              "（也可以在新建时用 --pages N 直接给定）")


def cmd_doc(args: argparse.Namespace) -> None:
    """按需铺一份文件模板。

    `new` 只建 plan.md 与 inputs.md；文案与风格锁等到真到那一步再铺。
    这样「文件在不在」才能当作「这一步做没做」的进度信号——
    提前铺空壳的后果是后面的会话看见 `copy.md` 就当成文案已写，跳过整个文案环节。
    """
    project = project_dir(args.name)
    tpl = DOC_TEMPLATES.get(args.template)
    if tpl is None:
        die(f"不支持的模板：{args.template}（可选：{'、'.join(DOC_TEMPLATES)}）")
    target = project / tpl
    if target.exists() and not args.force:
        die(f"{tpl} 已存在：{target}"
            "（要重新铺一份空模板加 --force，会覆盖现有内容；只想看进度用 status）")
    state = read_state(project)
    values = dict(PROJECT=state.get("project") or project.name,
                  DATE=now()[:10], PLATFORM=state.get("platform") or "xiaohongshu")
    target.write_text(fill((TEMPLATES_DIR / tpl).read_text(encoding="utf-8"), **values), encoding="utf-8")
    print(f"已铺：{target}")
    if tpl == "copy.md":
        print("填完跑：python3 scripts/check_copy.py "
              f"{target} --plan {project / 'plan.md'}")
        print("承诺与标题另跑：python3 scripts/check_promise.py "
              f"{target} --plan {project / 'plan.md'} --spec {project / 'pages' / 'P01' / 'spec.md'}")


BRIEF_OPEN_VERDICTS = ("viral", "forced")   # 闸门放行、真的会拆出页序，也就必须有 brief


def brief_verdict(project: Path) -> str:
    """`note-analysis.md` 里「爆款判定」的结论；没有分析文件或读不出时返回空串。

    只有 `viral` / `forced` 会产出页序与重组，也才需要 `note-brief.md`。
    `not_viral` / `undecided` 不拆，没有 brief 是正常路径。
    """
    analysis = project / "note-analysis.md"
    if not analysis.is_file():
        return ""
    try:
        import check_note_analysis as cna
    except ImportError:          # 技能目录不完整时不拦，交给对应的检查脚本报
        return ""
    try:
        secs = cna.read_sections(analysis.read_text(encoding="utf-8"))
        return cna.read_viral(secs).get("verdict", "")
    except (OSError, ValueError):
        return ""


def brief_gate(project: Path) -> tuple[str, str] | None:
    """写第一张规格单前的交接检查。返回 (判定结论, 问题描述)，无需拦截时返回 None。

    规则（`references/note-brief.md`）：生图只吃图文规格，不直接读拆解报告。
    没有这道检查时，整条规则只活在文档里——阶段表不提，就没有任何一步会执行它。
    """
    verdict = brief_verdict(project)
    if verdict not in BRIEF_OPEN_VERDICTS:
        return None
    brief = project / "note-brief.md"
    if not brief.is_file():
        return verdict, "缺 note-brief.md（图文规格）"
    if "TODO" in brief.read_text(encoding="utf-8"):
        return verdict, "note-brief.md 还有 TODO 未填完"
    return None


def cmd_page(args: argparse.Namespace) -> None:
    project = project_dir(args.name)
    page = norm_page(args.page)
    pdir = project / "pages" / page
    spec = pdir / "spec.md"
    state = read_state(project)
    total = state.get("config", {}).get("pages_total") or "N"
    gate_note = ""
    if not spec.exists():
        blocked = brief_gate(project)
        if blocked:
            verdict, problem = blocked
            if not args.allow_no_brief:
                die(
                    f"{problem}（爆款判定结论：{verdict}）。\n"
                    "生图只能从图文规格来，不能直接读拆解报告（references/note-brief.md）。\n"
                    f"先跑：python3 scripts/build_brief.py --record {project.name}/inputs/note-*.md "
                    f"--analysis {project.name}/note-analysis.md --out {project.name}/note-brief.md\n"
                    f"补完 TODO 后跑：python3 scripts/check_note_brief.py {project.name}/note-brief.md\n"
                    "确属历史项目、要跳过交接，加 --allow-no-brief，并在交付报告里写明跳过了这一步。"
                )
            print(f"警告：{problem}；已按 --allow-no-brief 继续。规格单仍须自己保证不混进归纳。")
            gate_note = "（--allow-no-brief）"
    pdir.mkdir(parents=True, exist_ok=True)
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
    write_state(project, state, f"{page} 建立规格单{gate_note}")
    print(f"已准备：{pdir}")


IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def page_images(pdir: Path) -> list[Path]:
    """本页目录下所有图片，按名字排序。找图失败时用来提示「其实有哪些」。"""
    if not pdir.is_dir():
        return []
    return sorted(p for p in pdir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)


def next_version(pdir: Path) -> str:
    """下一个可用的版本号：已有 v1、v3 时给 v4，没有就给 v1。"""
    used = [int(m.group(1)) for p in page_images(pdir)
            if (m := re.fullmatch(r"v(\d+)\.png", p.name, re.I))]
    return f"v{max(used) + 1}" if used else "v1"


def cmd_import_image(args: argparse.Namespace) -> None:
    """把生成器产出的图片收进 `pages/PNN/vN.png`。

    生图工具的文件名通常是「提示词前缀＋时间戳」的长中文名，还可能落在别的目录；
    `adopt` 只认 `vN.png`。这一步只负责改名与归位，**不标记采用**——
    质检方式要在 `adopt --qa` 时声明，两件事不能合并。
    """
    project = project_dir(args.name)
    page = norm_page(args.page)
    src = Path(args.source).expanduser()
    if not src.is_file():
        die(f"源图片不存在：{src}")
    if src.suffix.lower() not in IMAGE_SUFFIXES:
        die(f"不是图片文件：{src}（支持 {' '.join(IMAGE_SUFFIXES)}）")

    pdir = project / "pages" / page
    pdir.mkdir(parents=True, exist_ok=True)
    version = (args.version if args.version.startswith("v") else "v" + args.version) \
        if args.version else next_version(pdir)
    dest = pdir / f"{version}.png"
    if dest.exists() and not args.force:
        die(f"{dest.name} 已存在。要覆盖加 --force，或换个版本号 --version vN"
            f"（下一个可用：{next_version(pdir)}）")

    if src.suffix.lower() == ".png":
        shutil.copy(src, dest)
    else:
        # 转成 PNG：后续 adopt / fit / OCR 都按 .png 走，格式不统一会在后半段炸
        try:
            from PIL import Image
        except ImportError:
            die(f"源图是 {src.suffix}，转 PNG 需要 Pillow。没装的话先转成 .png 再导入")
        with Image.open(src) as im:
            im.save(dest, "PNG")

    size = ""
    try:
        from PIL import Image
        with Image.open(dest) as im:
            w, h = im.size
        ratio = "3:4" if abs(w / h - 3 / 4) < 0.01 else f"不是 3:4（{w}x{h}）"
        size = f"{w}x{h}，{ratio}"
    except Exception:  # noqa: BLE001 — 读尺寸只为提示，读不出来不该让导入失败
        pass

    print(f"已导入：{src.name} → pages/{page}/{version}.png" + (f"（{size}）" if size else ""))
    if size and "不是 3:4" in size:
        print(f"提示：尺寸不是 3:4，用 python3 scripts/image_tools.py fit pages/{page}/{version}.png"
              f" pages/{page}/{version}.png 裁切")
    print(f"下一步：python3 scripts/workspace.py adopt {args.name} {page} {version} --qa <pass|pass-script-only|unchecked>")


def cmd_adopt(args: argparse.Namespace) -> None:
    project = project_dir(args.name)
    page = norm_page(args.page)
    version = args.version if args.version.startswith("v") else "v" + args.version
    pdir = project / "pages" / page
    src = pdir / f"{version}.png"
    if not src.is_file():
        # 找不到时列出实际有哪些图——只说「找不到 v1.png」等于让用户自己猜该改哪个名字
        others = [p.name for p in page_images(pdir)]
        if others:
            die(f"找不到 {src.name}，但 {page} 目录下有：{'、'.join(others)}\n"
                f"用 python3 scripts/workspace.py import-image {args.name} {page} <图片路径> 导入并改名为规范名")
        die(f"找不到 {src}（{page} 目录下没有图片）。生成后用 "
            f"python3 scripts/workspace.py import-image {args.name} {page} <图片路径> 导入")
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
    # 页数没登记时按策划回写一次。只补空，不覆盖已登记的值——
    # 策划中途增减页后用户可能手动改过，adopt 不该把它冲掉。
    inferred = 0
    cfg = state.setdefault("config", {})
    if not isinstance(cfg.get("pages_total"), int):
        n = planned_page_count(project)
        if n:
            cfg["pages_total"] = n
            inferred = n
    shutil.copy(src, project / "final" / f"{page}.png")
    write_state(project, state, f"{page} 采用 {version}（质检：{qa_value}）")
    print(f"{page} 采用 {version} → final/{page}.png（qa：{qa_value}）")
    if qa_value != "pass":
        print("提醒：本页未经视觉检查，交付前需逐张人工抽查，报告里注明「未经视觉检查」")
    if inferred:
        print(f"提示：config.pages_total 原本未设置，已按 plan.md 的 {inferred} 个页块写为 {inferred}。"
              f"与策划不符时用 python3 scripts/workspace.py state {args.name} config.pages_total <页数> 更正")


def cmd_block(args: argparse.Namespace) -> None:
    project = project_dir(args.name)
    page = norm_page(args.page)
    state = read_state(project)
    entry = state.setdefault("pages", {}).setdefault(page, {"versions": []})
    entry["status"] = "blocked"
    entry["blocked_reason"] = args.reason
    write_state(project, state, f"{page} 待处理：{args.reason}")
    print(f"{page} 已记为待处理：{args.reason}")


def prereq_blocking(state: dict) -> list[str]:
    """列出未确认或缺失的必需项（references/prerequisites.md §四）。

    老项目没有 `prerequisites` 字段时返回空：这项检查只对新流程生效，不给已有项目
    的交付制造意外阻塞。`unconfirmed` 与 `missing` 都算阻塞——「没报错」不等于
    「已确认」，Q6（已登录）这类脚本查不了的项只能由用户的话支撑。
    """
    pre = state.get("prerequisites") or {}
    items = pre.get("items") or {}
    need = PREREQ_SCENARIOS.get(pre.get("scenario") or "", [])
    bad: list[str] = []
    for key, entry in items.items():
        if not isinstance(entry, dict):
            continue
        if not entry.get("required", key in need):
            continue
        status = entry.get("status") or "unconfirmed"
        if status not in PREREQ_PASS:
            bad.append(f"{key} {PREREQ_ITEMS.get(key, '')}（{status}）")
    return bad


def cmd_prereq(args: argparse.Namespace) -> None:
    """登记前置条件清单（references/prerequisites.md）。

    三种用法：`--scenario` 定场景并初始化必需项，`--item` + `--status` 记单项结果，
    只给项目名（或 `--show`）则打印当前清单。**不写就是不满足**：默认 `unconfirmed`,
    与 `missing` 一样阻塞取数。
    """
    project = project_dir(args.name)
    state = read_state(project)
    pre = state.setdefault("prerequisites", {"scenario": None, "checked_at": None, "items": {}, "note": ""})
    items = pre.setdefault("items", {})

    if args.scenario:
        if args.scenario not in PREREQ_SCENARIOS:
            die(f"未知场景 {args.scenario}，可选：{', '.join(PREREQ_SCENARIOS)}")
        need = PREREQ_SCENARIOS[args.scenario]
        pre["scenario"] = args.scenario
        pre["checked_at"] = now()
        for key in PREREQ_ITEMS:
            if key in PREREQ_RETIRED:
                items.pop(key, None)
                continue
            entry = items.setdefault(key, {})
            entry["required"] = key in need
            if key not in need:
                entry["status"] = "not-required"
            elif entry.get("status") in (None, "not-required"):
                entry["status"] = "unconfirmed"
        write_state(project, state, f"前置条件场景 = {args.scenario}（需核对 {len(need)} 项）")

    if args.item:
        key = args.item.strip().upper()
        if key not in PREREQ_ITEMS:
            die(f"未知条目 {args.item}，可选：{', '.join(k for k in PREREQ_ITEMS if k not in PREREQ_RETIRED)}")
        if key in PREREQ_RETIRED:
            die(f"{key} 已停用：它对应的小红书接口通道已移除（references/prerequisites.md §二之末）")
        if not args.status:
            die("--item 必须同时给 --status")
        if args.status not in PREREQ_STATUS:
            die(f"--status 只能是 {', '.join(PREREQ_STATUS)}")
        if args.status == "waived" and not (args.note or "").strip():
            die("waived 必须用 --note 写明放弃了什么、走哪条降级")
        entry = items.setdefault(key, {})
        entry["status"] = args.status
        entry["required"] = key in PREREQ_SCENARIOS.get(pre.get("scenario") or "", [])
        if args.note:
            entry["note"] = args.note
        pre["checked_at"] = now()
        write_state(project, state, f"前置条件 {key} = {args.status}")

    scenario = pre.get("scenario")
    print(f"前置条件（场景 {scenario or '未定'}）  核对时间：{pre.get('checked_at') or '-'}")
    if not scenario:
        print("  尚未定场景：--scenario wechat-ref | xhs-cdp | none")
        return
    if not PREREQ_SCENARIOS[scenario]:
        print("  本场景不需要前置条件（微信原创、无参照或只策划）")
        return
    for key in PREREQ_ITEMS:
        if key in PREREQ_RETIRED:
            continue
        entry = items.get(key) or {}
        status = entry.get("status") or "unconfirmed"
        if status in ("confirmed", "waived"):
            mark = "[x]"
        elif status == "not-required":
            mark = "[-]"
        else:
            mark = "[ ]"
        note = f"  // {entry['note']}" if entry.get("note") else ""
        print(f"  {mark} {key} {PREREQ_ITEMS[key]} —— {status}{note}")
    blockers = prereq_blocking(state)
    if blockers:
        print(f"阻塞取数：{len(blockers)} 项未确认或缺失（" + "、".join(b.split(" ")[0] for b in blockers) + "）")
    else:
        print("必需项均已确认，可以进入取数")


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


def derive_qa_mode(mode: str, see: str) -> str:
    """按 render-routing.md §二 的表推质检方式。

    为什么必须由脚本推、不允许手填：`qa_mode` 决定 `adopt --qa pass` 能不能过、
    `gate` 拦不拦。手填的话，「能看图」的环境可以填 `unchecked` 自我降级图省事，
    反过来「不能看图」也能填 `visual` 骗过闸门——而这个字段的全部作用就是防这个。
    `see` 为 unknown 时按不能看图处理（宁可拦，不可放过）。
    """
    if mode == "none":
        return "unchecked"
    return "visual" if see == "yes" else "script+ocr"


def cmd_render(args: argparse.Namespace) -> None:
    """写 state.json 的 render 段，并同步 capabilities 与 qa_mode。

    单独一个子命令，不用 `state render.xxx` 逐字段写：那要写五个字段，
    漏一个就留下自相矛盾的记录（实测有项目 `mode=none` 却 `qa_mode=visual`）。
    """
    project = project_dir(args.name)
    state = read_state(project)
    render = state.setdefault("render", {})

    if render.get("locked") and not args.force:
        die(f"渲染已在 P1 采用时锁定（mode={render.get('mode') or '未定'}），同一套图中途不换。\n"
            f"确实要换，按「改变主风格」处理：重新生成并确认 P1，已完成的页按新风格重做；\n"
            f"确认后加 --force 再执行一次。")

    mode = args.mode
    if mode is None:
        # 没给 --mode 就按生图能力推：能生图 → native，不能 → none。
        # 不推 api：那要求用户已配好 KEY，光看能力推不出来。
        if args.generate == "yes":
            mode = "native"
        elif args.generate == "no":
            mode = "none"
        else:
            die("没给 --mode 时，--generate 必须是 yes 或 no，否则推不出路线。")

    if mode in ("native", "api") and args.generate == "no":
        die(f"--mode {mode} 需要生图能力，但 --generate no 说明用不了。\n"
            f"改成 --generate yes；确实不能生图请用 --mode none。")

    qa_mode = derive_qa_mode(mode, args.see)

    render["mode"] = mode
    render["capabilities"] = {
        "generate": {"yes": True, "no": False}.get(args.generate),
        "see": {"yes": True, "no": False}.get(args.see),
    }
    render["reference_support"] = args.reference_support
    render["qa_mode"] = qa_mode
    if args.tool:
        render["tool"] = args.tool
    if args.model:
        render["model"] = args.model

    write_state(project, state, f"render: mode={mode} qa_mode={qa_mode}")

    print(f"渲染路线：{mode}   参考图：{args.reference_support}   质检方式：{qa_mode}")
    if mode == "none":
        print("· 不出图：先完成策划和文案，并说明怎样才能出图")
    elif args.see == "unknown":
        print("⚠ 没说明能不能看图，按「不能」处理：交付说明须写明「未经视觉检查」")
    elif qa_mode == "script+ocr":
        print("· 不能看图：只能靠 OCR 抽查，交付说明须写明「未经视觉检查」")
    if args.reference_support == "unknown":
        print("· 参考图支持未知：先出 1 页含素材的样张验证，不通过按 no 处理")
    if render.get("locked"):
        print("· 注意：该项目 render.locked 仍为 true，本次是 --force 覆盖")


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
    pre = state.get("prerequisites") or {}
    if pre:
        scenario = pre.get("scenario")
        if not scenario:
            print("前置条件：未登记（workspace.py prereq <项目> --scenario wechat-ref | xhs-cdp | none）")
        else:
            need = PREREQ_SCENARIOS.get(scenario, [])
            entries = pre.get("items") or {}
            confirmed = sum(1 for k in need if (entries.get(k) or {}).get("status") in PREREQ_PASS)
            blockers = prereq_blocking(state)
            tail = ("  阻塞：" + "、".join(b.split(" ")[0] for b in blockers)) if blockers else ""
            print(f"前置条件：{scenario}  已确认 {confirmed}/{len(need)}{tail}")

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
    copy_path = project / "copy.md"
    if not copy_path.exists():
        # 未创建与未填写是两件事：new 不再提前铺空壳，所以「不存在」只是还没到文案阶段
        issues.append(f"copy.md 未创建（还没到文案阶段；铺模板用 workspace.py doc {state.get('project') or project.name} copy）")
    else:
        copy = copy_path.read_text(encoding="utf-8")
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

# 封面第一视角三问（promise-chain.md §三之二）。脚本只验在不在、有没有实质内容。
FIRST_LOOK_FIELDS = ("缩略图 3 秒", "抓眼", "代入")
FIRST_LOOK_PLACEHOLDER = {"未填", "仅封面需要", "通过", "还行", "无", "没看", "略"}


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


def first_look_evidence(page_dir: Path) -> tuple[bool, str]:
    """封面 P01 的「第一视角」三问是否留下了实质记录。

    这三问是主观判断（会不会点），脚本判不了对不对，只判「有没有真的看过」：
    缺行、只写「未填 / 通过 / 还行 / 无」，或不足 6 个字，都按没看过处理。
    「代入」允许写「不适用」（封面无人物）。规则见 promise-chain.md §三之二。

    为什么要单独卡这道：2026-12-07 版把这三问写在 templates/qa.md 的 HTML 注释里，
    而本文件解析 qa.md 时会先把注释整段删掉——规则写了却没有一步读它。
    """
    path = page_dir / "qa.md"
    if not path.is_file():
        return False, "缺少 qa.md"
    text = re.sub(r"(?s)<!--.*?-->", "", path.read_text(encoding="utf-8"))
    got: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("- 第一视角："):
            continue
        parts = re.split(r"[｜|]", line[len("- 第一视角："):], maxsplit=1)
        if len(parts) < 2:
            continue
        got[parts[0].strip()] = parts[1].strip()
    missing = [f for f in FIRST_LOOK_FIELDS if not got.get(f)]
    if missing:
        return False, f"封面缺「第一视角：{' / '.join(missing)}」（promise-chain.md §三之二）"
    for field in ("缩略图 3 秒", "抓眼"):
        value = got[field]
        if value in FIRST_LOOK_PLACEHOLDER or len(value) < 6:
            return False, f"「第一视角：{field}」没有实质内容（只写了「{value}」）"
    other = got["代入"]
    if other != "不适用" and (other in FIRST_LOOK_PLACEHOLDER or len(other) < 6):
        return False, f"「第一视角：代入」没有实质内容（只写了「{other}」）"
    return True, ""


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

    for item in prereq_blocking(state):
        errors.append(f"前置条件未确认：{item}（references/prerequisites.md，用 workspace.py prereq 登记）")

    finals = sorted(p.stem for p in (project / "final").glob("P*.png"))
    if not isinstance(total, int) or total <= 0:
        # 报错要能直接照抄去修。缺配置和缺成品是两类问题，别混在一起让人猜。
        message = ("config.pages_total 未设置，无法核对页数。补写："
                   f"python3 scripts/workspace.py state {state.get('project') or project.name}"
                   " config.pages_total <页数>")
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
                    # 封面还要额外留下第一视角三问（promise-chain.md §三之二）
                    if page == "P01":
                        look_ok, look_why = first_look_evidence(project / "pages" / page)
                        if not look_ok:
                            message = f"{page} 封面缺第一眼记录：{look_why}"
                            if legacy:
                                warnings.append(message)
                            else:
                                errors.append(message)
                            need_manual.append(page)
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
    p.add_argument("--pages", type=int, help="策划页数；已知就直接记下，省掉后面 state config.pages_total")
    p.add_argument("--force", action="store_true"); p.set_defaults(func=cmd_new)
    p = sub.add_parser("doc", help="按需铺一份文件模板（copy / style-lock / character / note-brief）")
    p.add_argument("name"); p.add_argument("template")
    p.add_argument("--force", action="store_true", help="已存在也重新铺一份空的（会覆盖现有内容）")
    p.set_defaults(func=cmd_doc)
    p = sub.add_parser("page"); p.add_argument("name"); p.add_argument("page")
    p.add_argument("--allow-no-brief", action="store_true",
                   help="参照项目缺 note-brief.md 或仍有 TODO 时仍建页；会在 state 日志里留下标记")
    p.set_defaults(func=cmd_page)
    p = sub.add_parser("adopt"); p.add_argument("name"); p.add_argument("page"); p.add_argument("version")
    p.add_argument("--qa", default=None, choices=["pass", "visual", "pass-script-only", "unchecked"],
                   help="必填：pass=逐页看过图；pass-script-only=只跑了脚本；unchecked=没看图")
    p.set_defaults(func=cmd_adopt)
    p = sub.add_parser("import-image", help="把生成器产出的图片改名归位为 pages/PNN/vN.png")
    p.add_argument("name"); p.add_argument("page"); p.add_argument("source")
    p.add_argument("--version", help="指定版本号，如 v2；不给就用下一个可用号")
    p.add_argument("--force", action="store_true", help="覆盖已存在的同名文件")
    p.set_defaults(func=cmd_import_image)
    p = sub.add_parser("block"); p.add_argument("name"); p.add_argument("page"); p.add_argument("reason")
    p.set_defaults(func=cmd_block)
    p = sub.add_parser("prereq"); p.add_argument("name")
    p.add_argument("--scenario", choices=sorted(PREREQ_SCENARIOS))
    p.add_argument("--item", help="条目编号：Q1…Q8")
    p.add_argument("--status", choices=PREREQ_STATUS)
    p.add_argument("--note", default="")
    p.add_argument("--show", action="store_true")
    p.set_defaults(func=cmd_prereq)
    p = sub.add_parser("state"); p.add_argument("name"); p.add_argument("key"); p.add_argument("value")
    p.add_argument("--event", default=None)
    p.set_defaults(func=cmd_state)
    p = sub.add_parser("render", help="记录渲染路线并按能力推 qa_mode")
    p.add_argument("name")
    p.add_argument("--mode", choices=["native", "api", "none"], default=None,
                   help="不给就按 --generate 推：yes→native，no→none")
    p.add_argument("--generate", choices=["yes", "no", "unknown"], default="unknown",
                   help="环境里有没有可调用的生图工具")
    p.add_argument("--see", choices=["yes", "no", "unknown"], default="unknown",
                   help="当前模型能不能读取图片内容")
    p.add_argument("--reference-support", choices=["yes", "no", "unknown"], default="unknown",
                   help="生图工具能不能接收参考图并原样保留其中素材")
    p.add_argument("--tool", default=None, help="生图工具名，例如 WorkBuddy-ImageGen")
    p.add_argument("--model", default=None)
    p.add_argument("--force", action="store_true", help="已锁定仍要改（按「改变主风格」处理）")
    p.set_defaults(func=cmd_render)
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
