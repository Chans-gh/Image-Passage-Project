"""建页前的交接检查：参照项目没有填完的 note-brief.md 就不许写规格单。

这条规则原先只活在文档里——`note-brief.md` 的分层图、归属表、脚本都在，
但阶段表的命令列从不调用它，所以没有任何一步会真的执行它。
这里测的是把规则接到流程上之后的行为：`workspace.py page` 是写第一张
规格单的那一刻，也是漏掉交接的那一刻。
"""
from __future__ import annotations

ANALYSIS_VIRAL = """# 结构拆解

## 爆款判定
- 判定结论: viral
- 判定通道: T2
- 判定依据: 测试用，不参与真实判定
"""

ANALYSIS_UNDECIDED = ANALYSIS_VIRAL.replace("viral", "undecided")


def _env(workdir):
    """固定子进程编码：脚本输出的是中文，不能依赖本机 locale。"""
    return {"IMAGE_PASSAGE_WORKDIR": str(workdir), "PYTHONIOENCODING": "utf-8"}


def _project(run_script, workdir, pages=3):
    r = run_script("workspace.py", "new", "demo", "--platform", "xiaohongshu",
                   "--pages", str(pages), env=_env(workdir))
    assert r.returncode == 0, r.stderr
    return workdir / "demo"


def _page(run_script, workdir, page="P01", *extra):
    return run_script("workspace.py", "page", "demo", page, *extra, env=_env(workdir))


def test_viral_without_brief_blocks(run_script, tmp_path):
    proj = _project(run_script, tmp_path)
    (proj / "note-analysis.md").write_text(ANALYSIS_VIRAL, encoding="utf-8")

    r = _page(run_script, tmp_path)

    assert r.returncode == 1, "参照项目缺 brief 时仍建了页，交接会被静默跳过"
    assert "note-brief.md" in r.stderr
    assert "build_brief.py" in r.stderr, "只说缺什么、没说怎么补"
    assert not (proj / "pages" / "P01" / "spec.md").exists(), "拒绝时不应留下半成品"


def test_viral_with_unfilled_todo_blocks(run_script, tmp_path):
    proj = _project(run_script, tmp_path)
    (proj / "note-analysis.md").write_text(ANALYSIS_VIRAL, encoding="utf-8")
    (proj / "note-brief.md").write_text("# 图文规格\n\n- claim: TODO 读正文\n", encoding="utf-8")

    r = _page(run_script, tmp_path)

    assert r.returncode == 1
    assert "TODO" in r.stderr
    assert "check_note_brief.py" in r.stderr


def test_viral_with_filled_brief_passes(run_script, tmp_path):
    proj = _project(run_script, tmp_path)
    (proj / "note-analysis.md").write_text(ANALYSIS_VIRAL, encoding="utf-8")
    (proj / "note-brief.md").write_text("# 图文规格\n\n- claim: 「原文」\n", encoding="utf-8")

    r = _page(run_script, tmp_path)

    assert r.returncode == 0, r.stderr
    assert (proj / "pages" / "P01" / "spec.md").is_file()


def test_undecided_without_brief_passes(run_script, tmp_path):
    """闸门关闭时不拆，也就没有 brief——这是正常路径，不能拦。"""
    proj = _project(run_script, tmp_path)
    (proj / "note-analysis.md").write_text(ANALYSIS_UNDECIDED, encoding="utf-8")

    r = _page(run_script, tmp_path)

    assert r.returncode == 0, r.stderr


def test_original_project_without_analysis_passes(run_script, tmp_path):
    """原创项目没有拆解报告，本来就不需要 brief。"""
    _project(run_script, tmp_path)

    r = _page(run_script, tmp_path)

    assert r.returncode == 0, r.stderr


def test_allow_no_brief_escape_hatch_is_recorded(run_script, tmp_path):
    proj = _project(run_script, tmp_path)
    (proj / "note-analysis.md").write_text(ANALYSIS_VIRAL, encoding="utf-8")

    r = _page(run_script, tmp_path, "P01", "--allow-no-brief")

    assert r.returncode == 0, r.stderr
    assert "警告" in r.stdout
    state = (proj / "state.json").read_text(encoding="utf-8")
    assert "--allow-no-brief" in state, "跳过了交接却没留下痕迹，交付时无从核对"


def test_existing_page_is_not_blocked_later(run_script, tmp_path):
    """已经建好的页不受影响：检查只在写规格单那次生效，否则历史项目会被锁死。"""
    proj = _project(run_script, tmp_path)
    (proj / "note-analysis.md").write_text(ANALYSIS_VIRAL, encoding="utf-8")
    (proj / "note-brief.md").write_text("# 图文规格\n", encoding="utf-8")
    assert _page(run_script, tmp_path).returncode == 0

    (proj / "note-brief.md").unlink()
    r = _page(run_script, tmp_path)

    assert r.returncode == 0, r.stderr
