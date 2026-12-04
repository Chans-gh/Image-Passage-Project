#!/usr/bin/env python3
"""检查当前环境能做什么，并给出渲染路线建议（references/render-routing.md）。

    python3 env_check.py --can-generate yes|no --can-see yes|no [--reference-support yes|no|unknown] [--json] [--quick]
    python3 env_check.py --scenario wechat-ref|xhs-cdp|none

--can-generate：当前环境里有没有原生生图工具（由模型根据自己可用的工具判断）
--can-see：当前模型能不能看图（能否读取图片内容）
--reference-support：当前生图工具能不能接收参考图（决定含保真素材的页能否出图）
--scenario：按 references/prerequisites.md 逐项报出该场景缺哪一项前置条件
--quick 跳过需要启动外部进程的检查（tesseract 语言包）
脚本本身检查：Python 依赖、Pillow、ffmpeg、tesseract、.env 配置，以及采集通道
xhs_cdp 是否就绪（MediaCrawler + CDP 端口，只读探测，不启动进程）。不会打印任何 KEY。

出图只有两条路线：native（环境自带多模态生图）与 api（第三方图片模型接口）。
两者都不具备时返回 none：先完成策划和文案，说明怎样才能出图。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    PREREQ_ITEMS,
    PREREQ_SCENARIOS,
    load_env,
    mask_secret,
    workdir,
)


def has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


CDP_PORT = 9222


def mediacrawler_status(quick: bool) -> dict:
    """查 MediaCrawler 这条采集通道能不能用（references/mediacrawler-capture.md）。

    只做只读探测：目录在不在、venv 在不在、CDP 端口通不通。**不启动任何进程**，
    也不读它的配置——那条通道用不用由用户决定，这里只回答「能不能」。

    路径只认 `MEDIACRAWLER_HOME`（`.env` 或进程环境变量，后者优先）：它是环境
    相关的东西，写死一个路径在别人的机器上必然是错的，而扫盘猜路径既慢又会误判。
    """
    import os

    from _common import load_env

    env, _ = load_env()
    home_raw = (os.environ.get("MEDIACRAWLER_HOME") or env.get("MEDIACRAWLER_HOME") or "").strip()
    if not home_raw:
        return {"available": False, "reason": "未设置 MEDIACRAWLER_HOME", "home": None,
                "venv": False, "cdp": None}

    home = Path(home_raw).expanduser()
    if not (home / "main.py").is_file():
        return {"available": False, "reason": "MEDIACRAWLER_HOME 下没有 main.py",
                "home": str(home), "venv": False, "cdp": None}

    venv = any((home / p).is_file() for p in (".venv/Scripts/python.exe", ".venv/bin/python"))

    # 端口探测只连不看内容：Chrome 136+ 不再提供 /json/version（访问会 404），
    # 拿 404 判「不可用」会误报。
    cdp = None
    if not quick:
        import socket

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            cdp = s.connect_ex(("127.0.0.1", CDP_PORT)) == 0

    ok = venv and (cdp is not False)
    if not venv:
        reason = "缺 .venv，先在 MediaCrawler 目录跑 uv sync"
    elif cdp is False:
        reason = (f"CDP 端口 {CDP_PORT} 未监听：chrome://inspect/#remote-debugging 勾选后重试"
                  f"（勾选后连接时还要在弹框点「允许」）")
    elif cdp is None:
        reason = "未探测 CDP（--quick）"
    else:
        reason = "可用"
    return {"available": ok, "reason": reason, "home": str(home), "venv": venv, "cdp": cdp}


def find_chrome() -> str | None:
    """找 Chrome 可执行文件：只查路径，不启动任何进程。"""
    import os

    found: list[str] = []
    for name in ("chrome", "google-chrome", "google-chrome-stable", "chromium"):
        exe = shutil.which(name)
        if exe:
            found.append(exe)
    if sys.platform == "win32":
        for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"),
                     os.environ.get("LOCALAPPDATA")):
            if base:
                found.append(str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"))
    elif sys.platform == "darwin":
        found.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    for path in found:
        if Path(path).is_file():
            return path
    return None


def prereq_report(scenario: str | None, mc: dict) -> dict:
    """按场景逐项给出前置条件状态（references/prerequisites.md）。

    三态：`ok` / `missing` / `unknown`。`unknown` 只给脚本查不了的项（链接、截图、
    登录态），**不算通过**——把 `unknown` 写成 `ok` 就是「把未确认当成已满足」。
    """
    if scenario is None:
        return {"scenario": None, "items": [], "missing": [], "needs_user": [],
                "note": "未指定 --scenario，未检查前置条件"}
    if scenario not in PREREQ_SCENARIOS:
        return {"scenario": scenario, "items": [], "missing": [], "needs_user": [],
                "note": f"未知场景 {scenario}，可选：{', '.join(PREREQ_SCENARIOS)}"}

    chrome = find_chrome()

    if mc.get("home") is None:
        q8 = ("missing", "未设置 MEDIACRAWLER_HOME")
    elif not mc.get("venv"):
        q8 = ("missing", f"{mc['home']} 下没有 .venv，先在该目录跑 uv sync")
    else:
        q8 = ("ok", mc["home"])

    cdp = mc.get("cdp")
    if cdp is True:
        # 端口通只是第一步：真正连接时 Chrome 会弹「要允许远程调试吗？」，60 秒内
        # 点「允许」才算连得上。这一步脚本查不了，所以只能报 unknown，不能报 ok。
        q7 = ("unknown", f"127.0.0.1:{CDP_PORT} 在监听；连接时还需在弹框点「允许」（60 秒内）")
    elif cdp is None:
        q7 = ("unknown", "未探测 CDP 端口（--quick）")
    else:
        q7 = ("missing", f"CDP 端口 {CDP_PORT} 未监听：chrome://inspect/#remote-debugging 勾选后重试")

    probes: dict[str, tuple[str, str]] = {
        "Q1": ("unknown", "需用户在对话中提供链接，脚本查不了"),
        "Q2": ("unknown", "需用户在对话中提供截图，脚本查不了"),
        "Q4": ("ok", f"可运行脚本（{sys.platform}）"),
        "Q5": ("ok", chrome) if chrome else ("missing", "未找到 Chrome 可执行文件"),
        "Q6": ("unknown", "需人工确认：脚本探不出登录态，不得默认通过"),
        "Q7": q7,
        "Q8": q8,
    }

    items = [{"id": key, "name": PREREQ_ITEMS[key], "check": probes[key][0], "detail": probes[key][1]}
             for key in PREREQ_SCENARIOS[scenario]]
    missing = [i["id"] for i in items if i["check"] == "missing"]
    needs_user = [i["id"] for i in items if i["check"] == "unknown"]
    return {
        "scenario": scenario,
        "items": items,
        "missing": missing,
        "needs_user": needs_user,
        "note": "脚本只回答「能不能」，结果仍需 workspace.py prereq 逐项登记" if items else "",
    }


def tesseract_status() -> tuple[bool, str]:
    exe = shutil.which("tesseract")
    if not exe:
        return False, "未安装"
    out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True)
    langs = out.stdout + out.stderr
    return ("chi_sim" in langs), ("可用（含中文）" if "chi_sim" in langs else "已安装，但缺少 chi_sim 中文包")


def main() -> None:
    parser = argparse.ArgumentParser(description="环境能力检查与渲染路线建议")
    parser.add_argument("--can-generate", choices=["yes", "no", "unknown"], default="unknown")
    parser.add_argument("--can-see", choices=["yes", "no", "unknown"], default="unknown")
    parser.add_argument("--reference-support", choices=["yes", "no", "unknown"], default="unknown")
    parser.add_argument("--scenario", choices=sorted(PREREQ_SCENARIOS),
                        help="按 references/prerequisites.md 检查该场景的前置条件")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()

    env, env_path = load_env()
    tess = (None, "跳过（--quick）") if args.quick else tesseract_status()
    mc = mediacrawler_status(args.quick)
    pre = prereq_report(args.scenario, mc)
    api_ready = bool(env.get("IMAGE_API_BASE_URL") and env.get("IMAGE_API_KEY"))
    asr_ready = bool(env.get("TRANSCRIBE_API_BASE_URL") and env.get("TRANSCRIBE_API_KEY"))
    mode_cfg = (env.get("RENDER_MODE") or "auto").lower()
    pillow_ok = has_module("PIL")

    notes: list[str] = []
    gen = args.can_generate
    if mode_cfg == "svg":
        notes.append("RENDER_MODE=svg 已停用：出图只支持 native 与 api，请修改 .env 后重试；本次按 auto 判定")
        mode_cfg = "auto"
    if mode_cfg in ("native", "api"):
        mode = mode_cfg
        reason = f".env 指定 RENDER_MODE={mode_cfg}"
        if mode == "native" and gen == "no":
            notes.append("RENDER_MODE=native，但当前环境没有生图工具：请改用 api")
        if mode == "api" and not api_ready:
            notes.append("RENDER_MODE=api，但 IMAGE_API_BASE_URL / IMAGE_API_KEY 未配置")
    elif gen == "yes":
        mode, reason = "native", "环境有原生生图工具"
    elif api_ready:
        mode, reason = "api", "没有原生生图工具，但已配置图片 API"
    else:
        mode, reason = "none", "无法出图：既没有生图工具，也没有配置图片 API"
        notes.append("可以先完成策划和文案；出图需要在 .env 中配置图片 API，或换到有生图工具的环境")
    if gen == "unknown" and mode_cfg == "auto":
        notes.append("未说明是否有原生生图工具，请用 --can-generate 告知后再判断")

    # 参考图：含保真素材（真实截图、照片）的页依赖它
    ref = args.reference_support
    if ref == "unknown" and api_ready:
        ref_mode = (env.get("IMAGE_API_REFERENCE_MODE") or "edits").lower()
        ref = "no" if ref_mode == "none" else "unknown"
    if ref == "no" and mode != "none":
        notes.append("生图工具不支持参考图：含真实截图或照片的页无法出图，请提前告知用户，把素材承载的信息移到正文")
    elif ref == "unknown" and mode != "none":
        notes.append("尚未确认生图工具是否支持参考图：先出 1 页含素材的样张验证，再批量")

    if args.can_see == "yes":
        qa = "visual"
    elif tess[0]:
        qa = "script+ocr"
    else:
        qa = "unchecked"
    if args.can_see != "yes":
        notes.append("模型不能看图：无法逐字核对图上文字。建议先只出 1 页让用户确认，报告里注明「未经视觉检查」")
    if not pillow_ok:
        notes.append("未安装 Pillow：image_tools.py（fit / mask / sheet）不可用，画幅适配与打码需要它")

    report = {
        "recommended_mode": mode,
        "reason": reason,
        "reference_support": ref,
        "qa_mode": qa,
        "capabilities": {"generate": gen, "see": args.can_see},
        "delivery": {
            "qa_mode": qa,
            "manual_spot_check_required": qa != "visual",
            "warning": None if qa == "visual" else
                       "未做视觉质检：交付前必须逐张人工抽查（标题、正文逐字、序号、页码、多余文字）",
        },
        "checks": {
            "python": sys.version.split()[0],
            "pillow": pillow_ok,
            "requests": has_module("requests"),
            "ffmpeg": bool(shutil.which("ffmpeg")),
            "tesseract": tess[1],
            "doc_libs": {m: has_module(m) for m in ["pdfplumber", "pypdf", "docx", "pptx", "openpyxl"]},
            "mediacrawler": mc,
            "prerequisites": pre,
        },
        "env": {
            "env_file": str(env_path) if env_path else None,
            "RENDER_MODE": mode_cfg,
            "IMAGE_API": {"base_url": env.get("IMAGE_API_BASE_URL") or None, "key": mask_secret(env.get("IMAGE_API_KEY")),
                          "model": env.get("IMAGE_API_MODEL") or None, "reference_mode": env.get("IMAGE_API_REFERENCE_MODE") or "edits"},
            "TRANSCRIBE_API": "已配置" if asr_ready else "未配置",
            "workdir": str(workdir(env)),
        },
        "notes": notes,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    print(f"建议渲染路线：{mode}（{reason}）")
    print(f"参考图支持：{ref}    质检方式：{qa}")
    c = report["checks"]
    print(f"Pillow：{c['pillow']}  ffmpeg：{c['ffmpeg']}  tesseract：{c['tesseract']}")
    print(f"采集通道 xhs_cdp：{mc['reason']}"
          f"{'' if mc['available'] else '（不影响出图，只影响小红书能否取内页图）'}")
    if args.scenario:
        if not pre["items"]:
            print(f"前置条件（{pre['scenario']}）：{pre['note'] or '本场景不需要前置条件'}")
        else:
            ok = sum(1 for i in pre["items"] if i["check"] == "ok")
            head = f"前置条件（{pre['scenario']}）：{ok}/{len(pre['items'])} 项就绪"
            if pre["missing"]:
                head += f"，缺 {'、'.join(pre['missing'])}"
            if pre["needs_user"]:
                head += f"，需人工确认 {'、'.join(pre['needs_user'])}"
            print(head)
            for item in pre["items"]:
                mark = {"ok": "[x]", "missing": "[ ]", "unknown": "[?]"}[item["check"]]
                print(f"  {mark} {item['id']} {item['name']} —— {item['detail']}")
            print("  [x] 就绪  [ ] 缺失  [?] 脚本查不了，须用户确认后才算满足")
    print(f".env：{report['env']['env_file'] or '未找到'}  RENDER_MODE={mode_cfg}  图片 API：{report['env']['IMAGE_API']['key']}"
          f"  语音转写：{report['env']['TRANSCRIBE_API']}")
    print(f"工作区：{report['env']['workdir']}")
    if report["delivery"]["warning"]:
        print(f"⚠ {report['delivery']['warning']}")
    for n in notes:
        print("· " + n)


if __name__ == "__main__":
    main()
