"""L4 CLI 契约：B2 回测确认的缺陷，走子进程复现。

与 L1 的区别：这里测的是**用户真正敲的那条命令**的行为，
包括退出码。脚本内部函数写对了，CLI 仍可能返回错的退出码——
而退出码是 `set -e`、`&&` 链、CI 唯一的判断依据。

本文件只收 B2 回测中**已确认未修**的缺陷，每条一个 xfail。
不是回归网，是待办清单的可执行形式：`pytest` 每次都会提醒它还在。
"""
from __future__ import annotations

import pytest


# ─────────────────── 问题 6：palette 部分命中却返回 1 ───────────────────


def test_palette_partial_hit_exits_zero(run_script):
    """部分命中返回 0——命中的那些是可用结果，不该中断后续步骤。

    2026-12-07 修（D-05）。原实现 `sys.exit(1 if missing else 0)`，
    只要有一个没查到就整体返回 1，在 `set -e` / `a && b` 里会误中断。
    """
    r = run_script("palette.py", "resolve", "鼠尾草绿", "纸白", "墨黑", "台呢绿", "不存在色")
    assert "鼠尾草绿 = #9CAF88" in r.stdout, "前置假设变了：鼠尾草绿的 HEX 不对"
    assert r.returncode == 0, f"3 命中 2 未命中，仍返回 {r.returncode}"
    # 退出码放宽了，但「哪几个没查到」必须还在 stderr 里说清，否则用户以为全都定了
    assert "台呢绿" in r.stderr and "不存在色" in r.stderr
    assert "未命中" in r.stderr


def test_palette_all_miss_exits_one(run_script):
    """全部未命中返回 1 是对的——没有任何可用结果，退出码要能区分。

    这条与上一条成对：只验「该返回 0」会把退出码改成恒 0，
    那 `a && b` 里真的失败也不会断。
    """
    r = run_script("palette.py", "resolve", "不存在色甲", "不存在色乙")
    assert r.returncode == 1


def test_palette_all_hit_exits_zero(run_script):
    """全命中返回 0（当前正确，作为对照基准固定下来）。"""
    r = run_script("palette.py", "resolve", "鼠尾草绿", "纸白")
    assert r.returncode == 0
    assert "#9CAF88" in r.stdout


# ─────────────────── 问题 2：adopt 硬编码 vN.png ───────────────────


def _make_project(run_script, workdir, name="demo", pages=None):
    args = ["workspace.py", "new", name, "--platform", "xiaohongshu"]
    if pages:
        args += ["--pages", str(pages)]
    r = run_script(*args, env={"IMAGE_PASSAGE_WORKDIR": str(workdir)})
    assert r.returncode == 0, r.stderr
    return workdir / name


def _put_png(path, size=(1242, 1656)):
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (200, 220, 190)).save(path)


def test_adopt_accepts_canonical_name(run_script, tmp_path):
    """规范命名 `vN.png` 能 adopt（当前正确，作为对照基准）。"""
    proj = _make_project(run_script, tmp_path)
    _put_png(proj / "pages" / "P01" / "v1.png")
    r = run_script("workspace.py", "adopt", "demo", "P01", "v1", "--qa", "unchecked",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert (proj / "final" / "P01.png").exists()


def test_adopt_canonical_name_prints_qa_reminder(run_script, tmp_path):
    """`--qa unchecked` 时必须回显「未经视觉检查」——问题 1 的修复点之一，别改回去。"""
    proj = _make_project(run_script, tmp_path)
    _put_png(proj / "pages" / "P01" / "v1.png")
    r = run_script("workspace.py", "adopt", "demo", "P01", "v1", "--qa", "unchecked",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert "未经视觉检查" in r.stdout


def test_adopt_error_lists_existing_images(run_script, tmp_path):
    """找不到图时，报错要列出该目录实际有哪些图（D-06，2026-12-07 修）。

    只说「找不到 v1.png」等于让用户自己猜该改哪个名字——
    而生图工具的文件名是「提示词前缀＋时间戳」的长中文名，很难一眼对上。
    """
    proj = _make_project(run_script, tmp_path)
    _put_png(proj / "pages" / "P01" / "_任务_20261207_封面.png")
    r = run_script("workspace.py", "adopt", "demo", "P01", "v1", "--qa", "unchecked",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 1
    assert "_任务_20261207_封面.png" in r.stderr, f"没列出实际存在的图：{r.stderr}"
    assert "import-image" in r.stderr, "没告诉用户怎么办"


def test_import_image_renames_to_canonical(run_script, tmp_path):
    """`import-image` 把生成器默认命名改成 `vN.png`（D-06 的正解）。"""
    proj = _make_project(run_script, tmp_path)
    src = tmp_path / "gen" / "_任务_20261207_封面.png"
    _put_png(src)
    r = run_script("workspace.py", "import-image", "demo", "P01", str(src),
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert (proj / "pages" / "P01" / "v1.png").exists()
    # 导入不等于采用：adopt 才声明质检方式，两件事不能合并
    assert not (proj / "final" / "P01.png").exists()
    assert "adopt" in r.stdout, "导入后要告诉用户下一步是 adopt"


def test_import_image_increments_version(run_script, tmp_path):
    """连续导入同一页，版本号递增，不覆盖上一版。"""
    proj = _make_project(run_script, tmp_path)
    src = tmp_path / "gen" / "a.png"
    _put_png(src)
    for _ in range(2):
        run_script("workspace.py", "import-image", "demo", "P01", str(src),
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    pdir = proj / "pages" / "P01"
    assert (pdir / "v1.png").exists() and (pdir / "v2.png").exists()


def test_import_image_converts_non_png(run_script, tmp_path):
    """非 PNG 要转成 PNG——后续 adopt / fit / OCR 全按 .png 走。"""
    from PIL import Image

    proj = _make_project(run_script, tmp_path)
    src = tmp_path / "gen" / "shot.jpg"
    src.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1242, 1656), (200, 220, 190)).save(src, "JPEG")
    r = run_script("workspace.py", "import-image", "demo", "P01", str(src),
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert (proj / "pages" / "P01" / "v1.png").exists()


def test_import_image_warns_on_wrong_ratio(run_script, tmp_path):
    """尺寸不是 3:4 要提示裁切，别让人直接采用。"""
    proj = _make_project(run_script, tmp_path)
    src = tmp_path / "gen" / "square.png"
    _put_png(src, size=(1024, 1536))     # 2:3
    r = run_script("workspace.py", "import-image", "demo", "P01", str(src),
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0
    assert "不是 3:4" in r.stdout
    assert "image_tools.py fit" in r.stdout


def test_import_image_rejects_missing_source(run_script, tmp_path):
    """源文件不存在要报错，不能静默建出空目录。"""
    _make_project(run_script, tmp_path)
    r = run_script("workspace.py", "import-image", "demo", "P01", str(tmp_path / "nope.png"),
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 1
    assert "不存在" in r.stderr


def test_import_image_then_adopt(run_script, tmp_path):
    """导入后能顺利 adopt——两步连起来才是完整闭环。"""
    proj = _make_project(run_script, tmp_path)
    src = tmp_path / "gen" / "_任务_20261207_封面.png"
    _put_png(src)
    run_script("workspace.py", "import-image", "demo", "P01", str(src),
               env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    r = run_script("workspace.py", "adopt", "demo", "P01", "v1", "--qa", "unchecked",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert (proj / "final" / "P01.png").exists()


# ─────────────────── 问题 7：页数不回写，gate 被锁死 ───────────────────


def test_status_shows_qa_breakdown(run_script, tmp_path):
    """`status` 要有质检分项（问题 7 已修的一半，别改回去）。"""
    _make_project(run_script, tmp_path)
    r = run_script("workspace.py", "status", "demo",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert "质检：" in r.stdout
    assert "未看图" in r.stdout


def test_status_strict_exits_two_when_unchecked(run_script, tmp_path):
    """有未看图页时 `status --strict` 退出码 2——问题 1 的兜底靠它。"""
    proj = _make_project(run_script, tmp_path)
    _put_png(proj / "pages" / "P01" / "v1.png")
    run_script("workspace.py", "adopt", "demo", "P01", "v1", "--qa", "unchecked",
               env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    r = run_script("workspace.py", "status", "demo", "--strict",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 2


def test_new_records_page_total_when_given(run_script, tmp_path):
    """`new --pages N` 要直接写进 state（2026-12-07 修 D-07）。

    页数在策划阶段才定，所以 `--pages` 是可选的；给了就说明用户开口说了页数，
    没必要让他再手敲一条 `state config.pages_total`。
    """
    r = run_script("workspace.py", "new", "demo", "--platform", "xiaohongshu", "--pages", "3",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    s = run_script("workspace.py", "status", "demo",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert "共 3 页" in s.stdout, s.stdout
    assert "共 ? 页" not in s.stdout


def test_new_without_pages_tells_how_to_set_it(run_script, tmp_path):
    """没给 `--pages` 时不算错，但要把补写命令打出来——否则用户不知道有这回事。"""
    r = run_script("workspace.py", "new", "demo", "--platform", "xiaohongshu",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0
    assert "config.pages_total" in r.stdout and "workspace.py state" in r.stdout


def _write_plan_blocks(project, blocks: int) -> None:
    """把 plan.md 的页块改成指定数量。adopt 靠它推页数。"""
    plan = project / "plan.md"
    text = plan.read_text(encoding="utf-8")
    head = text.split("## 逐页策划", 1)[0]
    body = "\n\n".join(f"### P{i:02d}｜第{i}页\n\n- 页面角色：\n" for i in range(1, blocks + 1))
    plan.write_text(head + "## 逐页策划\n\n" + body + "\n## 发布文案方向\n", encoding="utf-8")


def test_adopt_infers_page_total_from_plan(run_script, tmp_path):
    """页数没登记时，`adopt` 按 plan.md 的页块数回写（D-07 的另一半）。

    为什么按 plan.md 而不是 `pages/` 目录数：目录一边做一边建。
    策划 5 页、只建到 P02 时，按目录数得 2，`gate` 就只核对两页并放行，
    把「少做 3 页」说成「已经齐了」。
    """
    proj = _make_project(run_script, tmp_path)
    _write_plan_blocks(proj, 5)
    _put_png(proj / "pages" / "P01" / "v1.png")
    r = run_script("workspace.py", "adopt", "demo", "P01", "v1", "--qa", "unchecked",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert "5 个页块" in r.stdout, r.stdout

    s = run_script("workspace.py", "status", "demo",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert "共 5 页" in s.stdout, s.stdout


def test_adopt_does_not_overwrite_page_total(run_script, tmp_path):
    """已登记过页数时，adopt 不许覆盖。

    策划中途增减页后用户可能手改过 `pages_total`，adopt 只是归档一张图，
    没有资格重算页数。这条与上一条成对：只验「该回写」会导致每次 adopt 都重算。
    """
    proj = _make_project(run_script, tmp_path, pages=7)
    _write_plan_blocks(proj, 2)          # plan 只写了 2 个页块
    _put_png(proj / "pages" / "P01" / "v1.png")
    run_script("workspace.py", "adopt", "demo", "P01", "v1", "--qa", "unchecked",
               env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    s = run_script("workspace.py", "status", "demo",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert "共 7 页" in s.stdout, f"已登记的 7 页被 plan 的 2 个页块覆盖了：{s.stdout}"


def test_gate_hints_missing_page_total(run_script, tmp_path):
    """gate 缺页数时要给出能直接照抄的补写命令（D-08）。

    原来只报「✗ config.pages_total 未设置」，用户不知道该敲什么。
    缺配置和缺成品是两类问题，提示要能直接指向修法。
    """
    _make_project(run_script, tmp_path)
    r = run_script("workspace.py", "gate", "demo",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert "pages_total" in r.stdout
    assert "workspace.py state" in r.stdout, "只说了缺什么，没说怎么补"


# ─────────────────── D-01 连带发现：校验器在坏值上崩溃 ───────────────────


def _note_record(tmp_path, reads_value: str, reads_prec: str = "approx"):
    """造一份最小合法记录，只改 reads 那行。

    字段与来源按 note-contract 填：微信侧互动只能来自截图（`shot`），
    `metrics_verified` 一律 false，`collects` 微信常不显示所以标 unsupported。
    """
    text = f"""# 笔记记录

## 标识

- platform:            wechat
- note_id:            PVktqoWXAIvHYMr9q6sS4w
- url:                https://mp.weixin.qq.com/s/PVktqoWXAIvHYMr9q6sS4w
- captured_at:        2026-12-07
- capture_status:     ok
- collector:          wechat_page
- keyword:
- authorized_by:      user_link

## 内容

- title:              阳台种菜第一年
- body:               正文
- tags:               种菜
- author:             某人
- published_at:       2026-11-20
- service_type:       8

## 媒体

- media_count:        1

| seq | kind | url | width | height | note |
|---|---|---|---|---|---|
| 1 | image | https://mmbiz.qpic.cn/x.jpg | 1080 | 1440 | |

## 互动

| metric | value | precision | source |
|---|---|---|---|
| likes |  2560 | exact | shot |
| collects |  | unsupported |  |
| comments | 120 | exact | shot |
| shares | 800 | exact | shot |
| reads | {reads_value} | {reads_prec} | shot |

## 边界说明

- metrics_verified:   false
- rights:
- notes:
"""
    p = tmp_path / "rec.md"
    p.write_text(text, encoding="utf-8")
    return p


def test_note_record_does_not_crash_on_raw_display_value(run_script, tmp_path):
    """值写成「10万+」时要报错，不能抛 traceback（2026-12-07 修）。

    契约要求 `approx` 填换算后的下限（100000），但平台的显示就是这个样子，
    用户照着抄一遍是最自然的事。原来 `int("10万+")` 直接抛 ValueError，
    整个校验器崩掉——`bad-value` 那句本来已经写好的、能照抄的提示根本没机会打印。
    **校验器的第一职责是给出可读的判断，不是在自己已识别的问题上死掉。**
    """
    rec = _note_record(tmp_path, "10万+")
    r = run_script("check_note_record.py", str(rec))
    assert "Traceback" not in r.stderr, f"校验器崩了：{r.stderr[-400:]}"
    assert r.returncode == 1, "有错误时退出码应为 1"
    out = r.stdout + r.stderr
    assert "应为非负整数" in out
    # 提示要能直接照抄去改，只说「不合法」等于让人自己猜该填什么
    assert "100000" in out, "没告诉用户该换算成什么"


def test_note_record_accepts_normalized_approx(run_script, tmp_path):
    """归一化后（100000 + approx）必须通过——对照组。

    与上一条成对：只验「坏值要报错」会把校验器写成什么都报错，
    合法的下限写法就被一起拒绝了。
    """
    rec = _note_record(tmp_path, "100000")
    r = run_script("check_note_record.py", str(rec))
    assert r.returncode == 0, f"合法记录被判错了：{r.stdout}"
    assert "应为非负整数" not in r.stdout


# ──────────── 问题 5：未用「」标注的行绕过合规检查（2026-12-07 修） ────────────


def test_unmarked_spec_line_does_not_bypass_absolute_check(run_script, tmp_path):
    """`## 上图文字` 里一行没写「」，不能连合规词一起放过。

    原来的出口是 info `text-unmarked`「无法检查」，然后什么都不做。
    实测 `- 底部小字：这是全网最好的收纳方法` 在 `--commercial` 下
    errors=0——一个绝对化用语就这么过去了。
    **「没标注」只影响字数与跨来源比对，不影响「这一行里有没有违规词」。**
    """
    import json

    page = tmp_path / "pages" / "P01"
    page.mkdir(parents=True)
    (page / "spec.md").write_text(
        "# 页面规格单｜P01\n\n## 上图文字\n"
        "- 主标题：「黄叶先别急着浇水」\n"
        "- 底部小字：这是全网最好的收纳方法\n",
        encoding="utf-8",
    )
    r = run_script("check_copy.py", "--spec-dir", str(tmp_path / "pages"), "--commercial")
    data = json.loads(r.stdout)
    kinds = {i["type"]: i["level"] for i in data["issues"]}

    assert kinds.get("text-unmarked") == "warning", "未标注要升级成 warning，不能还是 info"
    assert kinds.get("text-absolute") == "error", "未标注行里的绝对化用语必须被拦住"
    assert r.returncode == 1


def test_marked_spec_line_behaves_identically(run_script, tmp_path):
    """对照组：同样的话写进「」里，报的是同一条 error——两者不该有不同待遇。

    与上一条成对。只验「裸行也要拦」会把实现写成「裸行一律报错」，
    补上「」就通过的行反倒过不去。
    """
    import json

    page = tmp_path / "pages" / "P01"
    page.mkdir(parents=True)
    (page / "spec.md").write_text(
        "# 页面规格单｜P01\n\n## 上图文字\n"
        "- 主标题：「黄叶先别急着浇水」\n"
        "- 底部小字：「这是全网最好的收纳方法」\n",
        encoding="utf-8",
    )
    r = run_script("check_copy.py", "--spec-dir", str(tmp_path / "pages"), "--commercial")
    data = json.loads(r.stdout)
    kinds = {i["type"]: i["level"] for i in data["issues"]}

    assert "text-unmarked" not in kinds
    assert kinds.get("text-absolute") == "error"
    assert r.returncode == 1


# ────── 双源比对误拦（2026-12-07 修）：6 个 error 里 4 个是排版差异 ──────


def _plan_spec(tmp_path, page_plan: str, page_spec: str):
    """造一对 plan.md / pages/P01/spec.md，行内文字用换行分条。"""
    (tmp_path / "pages" / "P01").mkdir(parents=True)
    (tmp_path / "plan.md").write_text(
        "# 策划\n\n## 逐页策划\n\n### P01｜封面\n\n" + page_plan, encoding="utf-8")
    (tmp_path / "pages" / "P01" / "spec.md").write_text(
        "# 页面规格单｜P01\n\n## 上图文字\n" + page_spec, encoding="utf-8")
    return tmp_path / "plan.md", tmp_path / "pages"


def test_compare_tolerates_supplement_and_linebreak(run_script, tmp_path):
    """实测场景：spec 补了来源条与页码、一句话被断成两行——不能因此 exit 1。

    这份写法在同项目的 7 页里出现 4 次，原来每页都报一个 error。
    """
    plan, spec = _plan_spec(
        tmp_path,
        "- 上图文字：\n  - 主标题：「今天一开始状态太糟糕了」\n",
        "- 主标题：「今天一开始」\n- 主标题：「状态太糟糕了」\n"
        "- 注释：「来源：红星新闻」\n- 注释：「4 / 7」\n",
    )
    r = run_script("check_copy.py", "--plan", str(plan), "--spec-dir", str(spec))
    assert r.returncode == 0, f"排版差异不该拦交付，却 exit {r.returncode}"
    assert "text-mismatch" not in r.stdout


def test_compare_still_blocks_real_missing_sentence(run_script, tmp_path):
    """对照组：真漏抄必须拦住并 exit 1——放宽不能宽到什么都不报。

    与上一条成对。只验「断行要放过」会把比对写成永远通过，
    规格单少抄一整句也查不出来。
    """
    plan, spec = _plan_spec(
        tmp_path,
        "- 上图文字：\n  - 主标题：「正文一」\n  - 副标题：「规格单漏抄了这句」\n",
        "- 主标题：「正文一」\n",
    )
    r = run_script("check_copy.py", "--plan", str(plan), "--spec-dir", str(spec))
    assert r.returncode == 1
    assert "规格单漏抄了这句" in r.stdout
    assert "漏抄" in r.stdout


# ─────────────────── render 子命令：能力 → 路线 → qa_mode ───────────────────
#
# 为什么要有这一组：`env_check.py` 能算出 recommended_mode，但**没有任何命令
# 把它写回 state.json**，只能靠 `state render.mode native` 逐字段手写五个字段。
# 实测留下的后果是三个项目 `mode=none` 却 `qa_mode=visual`——自相矛盾且无人发现，
# 因为没有任何一环会把两个字段放在一起校验。
#
# 每条都成对写：脚本推得出正确值，也要拦得住填错的值。


def _state(project):
    import json

    return json.loads((project / "state.json").read_text(encoding="utf-8"))


def test_render_native_derives_visual(run_script, tmp_path):
    """三项能力齐备 → native + visual（① 完整闭环）。

    这是「用 WorkBuddy 生图」这一环境的正确记录，作为基准固定下来。
    """
    project = _make_project(run_script, tmp_path, pages=3)
    r = run_script(
        "workspace.py", "render", "demo",
        "--mode", "native", "--generate", "yes", "--see", "yes",
        "--reference-support", "yes", "--tool", "WorkBuddy-ImageGen",
        env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)},
    )
    assert r.returncode == 0, r.stderr
    render = _state(project)["render"]
    assert render["mode"] == "native"
    assert render["capabilities"] == {"generate": True, "see": True}
    assert render["reference_support"] == "yes"
    assert render["qa_mode"] == "visual", "能看图却记成非 visual，adopt --qa pass 会被无辜拒绝"
    assert render["tool"] == "WorkBuddy-ImageGen"


def test_render_unknown_see_degrades_qa_mode(run_script, tmp_path):
    """没说能不能看图 → 按不能看处理（script+ocr），不能默认放行成 visual。

    反向陷阱：`see` 默认值是 unknown。若实现里写成 `visual if see != "no"`，
    不填就当能看图，`gate` 的「未看图不许交付」直接失效。
    """
    project = _make_project(run_script, tmp_path)
    r = run_script("workspace.py", "render", "demo", "--mode", "native", "--generate", "yes",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    render = _state(project)["render"]
    assert render["capabilities"]["see"] is None
    assert render["qa_mode"] == "script+ocr"


def test_render_none_mode_is_unchecked(run_script, tmp_path):
    """不出图的路线没有图可看，qa_mode 必须是 unchecked。

    哪怕环境能看图也一样：没有图，「看过图」这件事不存在。
    """
    project = _make_project(run_script, tmp_path)
    r = run_script("workspace.py", "render", "demo", "--mode", "none", "--generate", "no",
                   "--see", "yes", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert _state(project)["render"]["qa_mode"] == "unchecked"


def test_render_rejects_native_without_generate(run_script, tmp_path):
    """native 路线但生图能力为 no → 必须报错。

    这是最容易写错的一侧：只验「填对了能写进去」，这条自相矛盾的组合会被
    照单全收，然后状态里记着「能生图」而实际出不了图。
    """
    project = _make_project(run_script, tmp_path)
    r = run_script("workspace.py", "render", "demo", "--mode", "native", "--generate", "no",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 1
    assert "生图" in r.stderr
    assert _state(project)["render"]["mode"] in (None, "none"), "报错时不该把路线写成 native"


def test_render_infers_mode_from_generate(run_script, tmp_path):
    """不给 --mode 时按生图能力推：yes→native，no→none。

    让调用方少写一个必填参数，同时避免 native/no 这种矛盾组合出现在命令行上。
    """
    p1 = _make_project(run_script, tmp_path, name="能生图")
    r = run_script("workspace.py", "render", "能生图", "--generate", "yes",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert _state(p1)["render"]["mode"] == "native"

    p2 = _make_project(run_script, tmp_path, name="不能生图")
    r = run_script("workspace.py", "render", "不能生图", "--generate", "no",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert _state(p2)["render"]["mode"] == "none"


def test_render_inference_requires_known_generate(run_script, tmp_path):
    """既不给 --mode 也不说能力 → 报错，不许瞎猜一个写进去。"""
    _make_project(run_script, tmp_path)
    r = run_script("workspace.py", "render", "demo", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 1
    assert "--mode" in r.stderr or "--generate" in r.stderr


def test_render_refuses_when_locked(run_script, tmp_path):
    """已锁定（P1 采用后）不许改路线，除非 --force。

    换路线意味着已完成的页全部作废重做，不能一条命令悄悄改掉。
    """
    project = _make_project(run_script, tmp_path)
    run_script("workspace.py", "render", "demo", "--mode", "native", "--generate", "yes",
               "--see", "yes", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    run_script("workspace.py", "state", "demo", "render.locked", "true",
               env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})

    r = run_script("workspace.py", "render", "demo", "--mode", "none", "--generate", "no",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 1
    assert "锁定" in r.stderr
    assert _state(project)["render"]["mode"] == "native", "被拒绝时不该偷偷改掉已锁定的路线"

    r = run_script("workspace.py", "render", "demo", "--mode", "none", "--generate", "no", "--force",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert _state(project)["render"]["mode"] == "none"


def test_render_writes_log_entry(run_script, tmp_path):
    """改动要留痕：state.json 的 log 里必须有一条。

    直接改 JSON 会漏掉这条，之后没人知道路线是什么时候、因为什么变的。
    """
    project = _make_project(run_script, tmp_path)
    run_script("workspace.py", "render", "demo", "--mode", "native", "--generate", "yes",
               "--see", "yes", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    log = _state(project).get("log") or []
    assert any("render" in e.get("event", "") for e in log)


# ─────────────────── 问题 8：new 提前铺空壳，进度信号失真 ───────────────────
#
# 2026-12-08 修。`new` 原来把 copy.md / style-lock.md 一起铺成空模板，
# 于是「文件存在」不再等于「这一步做了」——后续会话看见 copy.md，
# 会把「模板在这」读成「文案已写」，跳过整个文案环节。
#
# 改法：new 只铺 plan.md、inputs.md、state.json；其余用 doc 到那一步再铺。


def test_new_does_not_precreate_later_files(run_script, tmp_path):
    project = _make_project(run_script, tmp_path)
    assert (project / "plan.md").is_file()
    assert (project / "inputs.md").is_file()
    assert (project / "state.json").is_file()
    for later in ("copy.md", "style-lock.md"):
        assert not (project / later).exists(), f"new 不该提前铺 {later}（会被读成这一步已做）"


def test_doc_creates_template_on_demand(run_script, tmp_path):
    project = _make_project(run_script, tmp_path)
    r = run_script("workspace.py", "doc", "demo", "copy", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    text = (project / "copy.md").read_text(encoding="utf-8")
    assert "## 承诺" in text, "铺出来的应是当前模板，不是空文件"
    assert "{{PROJECT}}" not in text, "占位符要替换掉，否则后面 check_copy 会判成未填写"


def test_doc_refuses_to_clobber_filled_file(run_script, tmp_path):
    """已存在的文件不许被覆盖——那等于把用户写好的文案清空。"""
    project = _make_project(run_script, tmp_path)
    run_script("workspace.py", "doc", "demo", "copy", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    (project / "copy.md").write_text("# 已经写好的文案\n", encoding="utf-8")

    r = run_script("workspace.py", "doc", "demo", "copy", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 1
    assert (project / "copy.md").read_text(encoding="utf-8") == "# 已经写好的文案\n"

    r = run_script("workspace.py", "doc", "demo", "copy", "--force",
                   env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr
    assert "## 承诺" in (project / "copy.md").read_text(encoding="utf-8")


def test_doc_rejects_unknown_template(run_script, tmp_path):
    _make_project(run_script, tmp_path)
    r = run_script("workspace.py", "doc", "demo", "foo", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 1
    assert "copy" in r.stderr, "报错要列出可用模板名，否则用户只能去翻代码"


# ─────────────────── 问题 9：封面「第一视角」没有留痕 ───────────────────
#
# 2026-12-08 修。三问原来写在 templates/qa.md 的 HTML 注释里，
# 而 qa_evidence() 解析前会先把注释整段删掉——规则写了，没有一步读它。
# 现在三问是真实字段，gate 对 P01 校验「在不在、有没有实质内容」。
#
# 只验存在性，不验对错：判「抓不抓眼」没有可复核依据。


def _visual_project(run_script, tmp_path, pages: int = 1):
    """建一个 qa_mode=visual、可以直接过 gate 的项目骨架。"""
    project = _make_project(run_script, tmp_path, pages=pages)
    env = {"IMAGE_PASSAGE_WORKDIR": str(tmp_path)}
    run_script("workspace.py", "render", "demo", "--mode", "native", "--generate", "yes",
               "--see", "yes", env=env)
    (project / "final").mkdir(exist_ok=True)
    for i in range(1, pages + 1):
        page = f"P{i:02d}"
        _put_png(project / "final" / f"{page}.png")
    return project


def _adopt_visual(run_script, tmp_path, page: str, qa_body: str):
    project = tmp_path / "demo"
    page_dir = project / "pages" / page
    page_dir.mkdir(parents=True, exist_ok=True)
    _put_png(page_dir / "v1.png")
    (page_dir / "qa.md").write_text(qa_body, encoding="utf-8")
    env = {"IMAGE_PASSAGE_WORKDIR": str(tmp_path)}
    return run_script("workspace.py", "adopt", "demo", page, "v1", "--qa", "pass", env=env)


def test_gate_blocks_cover_without_first_look(run_script, tmp_path):
    """封面只有「看图：是」，没有第一视角三行 → 拦。"""
    _visual_project(run_script, tmp_path)
    _adopt_visual(run_script, tmp_path, "P01",
                  "## v1 · 2026-01-01 10:00\n- 检查方式：visual\n"
                  "- 看图：是｜整页 1 张，标题正文页码均可辨认\n- 结论：通过\n")
    r = run_script("workspace.py", "gate", "demo", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 1
    assert "第一视角" in r.stdout


def test_gate_blocks_cover_with_placeholder_first_look(run_script, tmp_path):
    """三行都在但只写「未填」/「通过」→ 仍然拦（这是「填了字段」而不是「看过」）。"""
    _visual_project(run_script, tmp_path)
    _adopt_visual(run_script, tmp_path, "P01",
                  "## v1 · 2026-01-01 10:00\n- 检查方式：visual\n"
                  "- 看图：是｜整页 1 张，标题正文页码均可辨认\n"
                  "- 第一视角：缩略图 3 秒｜未填\n"
                  "- 第一视角：抓眼｜通过\n"
                  "- 第一视角：代入｜未填\n- 结论：通过\n")
    r = run_script("workspace.py", "gate", "demo", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 1
    assert "没有实质内容" in r.stdout


def test_gate_passes_cover_with_filled_first_look(run_script, tmp_path):
    """三问都写实 → 放行；「代入」允许写「不适用」（封面无人物）。"""
    _visual_project(run_script, tmp_path)
    _adopt_visual(run_script, tmp_path, "P01",
                  "## v1 · 2026-01-01 10:00\n- 检查方式：visual\n"
                  "- 看图：是｜整页 1 张，标题正文页码均可辨认\n"
                  "- 第一视角：缩略图 3 秒｜看懂｜3 步清掉重复照片，缩略图里没有糊掉的字\n"
                  "- 第一视角：抓眼｜米白底近黑字，明暗差在缩略图成立，橙色只涂在「3 步」\n"
                  "- 第一视角：代入｜不适用\n- 结论：通过\n")
    r = run_script("workspace.py", "gate", "demo", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stdout + r.stderr


def test_gate_does_not_require_first_look_on_inner_pages(run_script, tmp_path):
    """内页不要求三问：只有封面是「点不点」的决策点，内页是「看不看下去」。"""
    _visual_project(run_script, tmp_path, pages=2)
    good = ("## v1 · 2026-01-01 10:00\n- 检查方式：visual\n"
            "- 看图：是｜整页 1 张，标题正文页码均可辨认\n"
            "- 第一视角：缩略图 3 秒｜看懂｜3 步清掉重复照片，缩略图里没有糊掉的字\n"
            "- 第一视角：抓眼｜米白底近黑字，明暗差在缩略图成立，橙色只涂在「3 步」\n"
            "- 第一视角：代入｜不适用\n- 结论：通过\n")
    _adopt_visual(run_script, tmp_path, "P01", good)
    _adopt_visual(run_script, tmp_path, "P02",
                  "## v1 · 2026-01-01 10:00\n- 检查方式：visual\n"
                  "- 看图：是｜第五张图，标题正文页码 2 / 2 均可辨认\n- 结论：通过\n")
    r = run_script("workspace.py", "gate", "demo", env={"IMAGE_PASSAGE_WORKDIR": str(tmp_path)})
    assert r.returncode == 0, r.stdout + r.stderr


# ─────────────────── 问题 10：strip_watermark 就地运行会崩 ───────────────────
#
# 2026-12-08 加。不加 --out-dir 就地运行时，dst 就是 src 本身：
#   - 未识别到角标的分支走 `shutil.copy2(src, src)` → Windows 上 PermissionError
#     （源文件还被 PIL 打开着）
#   - 处理成功的分支 `out.save(dst)` 覆盖同路径也一样有风险
#
# 这条最容易被踩到：**近白底探测不到角标**（V12 实测）正是 SKIP 分支，
# 而「就地处理」是最自然的用法。当时没有任何测试覆盖这个脚本。
#
# 现在 SKIP 分支先 close 再判断是否真的需要复制，OK 分支走临时文件＋replace。


def _png_with_corner(path, base, corner=None, texture=False):
    """造一张带（或不带）右下角浅色角标的测试图。

    角标必须**断续**：`find_corner` 要求一行里有 ≥3 段墨迹，
    实心色块会被判成「地板亮带」而拒绝——这是设计如此，不是缺陷。
    """
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (1072, 1440), base)
    dr = ImageDraw.Draw(img)
    if texture:
        for y in range(0, 1440, 3):
            dr.line([(0, y), (1072, y)], fill=tuple(max(0, v - 4) for v in base))
    if corner:
        for ry in (1370, 1400):
            x = 1072 - 180
            for k in range(8):
                dr.line([(x + k * 22, ry), (x + k * 22 + 12, ry)], fill=corner, width=9)
    img.save(path)
    return path


def test_strip_watermark_inplace_does_not_crash_when_corner_missing(run_script, tmp_path):
    """近白底、探测不到角标、就地运行 → SKIP，不能崩。"""
    src = _png_with_corner(tmp_path / "near_white.png", (247, 247, 247))
    r = run_script("strip_watermark.py", str(src))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SKIP" in r.stdout
    assert "PermissionError" not in r.stderr
    from PIL import Image

    with Image.open(src) as img:
        assert img.size == (1072, 1440), "原图必须原样保留"


def test_strip_watermark_inplace_band_writes_pagenum(run_script, tmp_path):
    """纸纹底 + band + 就地运行 → 出图、写页码，尺寸不变。"""
    src = _png_with_corner(tmp_path / "paper.png", (228, 220, 202), (252, 252, 252), texture=True)
    r = run_script("strip_watermark.py", str(src), "--mode", "band",
                   "--start", "2", "--total", "5")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout and "页码 2 / 5" in r.stdout
    from PIL import Image

    with Image.open(src) as img:
        assert img.size == (1072, 1440)


def test_strip_watermark_inplace_fill_keeps_size(run_script, tmp_path):
    """纯平底 + fill + 就地运行 → 出图，尺寸不变。"""
    src = _png_with_corner(tmp_path / "card.png", (225, 225, 228), (252, 252, 252))
    r = run_script("strip_watermark.py", str(src), "--mode", "fill")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK" in r.stdout
    from PIL import Image

    with Image.open(src) as img:
        assert img.size == (1072, 1440)


def test_strip_watermark_dry_run_does_not_touch_file(run_script, tmp_path):
    """`--dry-run` 只看不写：文件字节必须一模一样。"""
    src = _png_with_corner(tmp_path / "card.png", (225, 225, 228), (252, 252, 252))
    before = src.read_bytes()
    r = run_script("strip_watermark.py", str(src), "--dry-run")
    assert r.returncode == 0, r.stderr
    assert "角标" in r.stdout
    assert src.read_bytes() == before
