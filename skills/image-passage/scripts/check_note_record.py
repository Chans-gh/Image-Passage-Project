#!/usr/bin/env python3
"""笔记记录契约检查：字段齐不齐、口径对不对、平台规则有没有破。

    python3 check_note_record.py <项目>/inputs/note-*.md
    python3 check_note_record.py <项目>/inputs/note-*.md --json

查 references/note-contract.md 第六节列出的十项，外加跨平台一致性：
微信的互动数只能来自截图（source = shot / user），且 metrics_verified 必须为 false；
小红书两条通道（`xhs_page` / `xhs_cdp`）都是页面值，metrics_verified 必须为 false。
`xhs_api`（第三方接口通道）已于 2026-12-07 停用，记录里出现即报 `collector-retired`。

本脚本不抓页面、不读图片、不判断内容好坏。只依赖标准库。
退出码：有 error 时为 1。

# >>> TRACE-BEGIN
开发期排查加 ``--trace`` 或设 ``IMAGE_PASSAGE_DEBUG=1``，会把输入副本、
解析中间态、逐项检查结果与最终报告写到 ``_trace/`` 下。默认关闭时零副作用。
# <<< TRACE-END
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# >>> TRACE-BEGIN
try:
    from _trace import NullTrace, make_trace
except ImportError:  # 发布版不含 _trace.py
    NullTrace = None  # type: ignore[assignment]
    make_trace = None  # type: ignore[assignment]

_TRACE = None  # 由 main() 设置；未开启时 _tr() 返回空操作对象


def _tr():
    """当前追踪器。发布版里这段整体被 strip_debug.py 移除，调用点也不会保留。"""
    return _TRACE if _TRACE is not None else NullTrace()
# <<< TRACE-END

PLATFORMS = {"xiaohongshu", "wechat"}
STATUSES = {"ok", "partial", "failed"}
COLLECTORS = {"xhs_page", "xhs_cdp", "wechat_page", "wechat_shot"}
# xhs_api 已停用（2026-12-07）：不再外接第三方接口。
# 取值保留在这里，只为给旧记录一个准确的说法——新记录一律不得使用。
# 与 PREREQ_RETIRED 同一做法：停用标出，不删除、不重编。
COLLECTORS_RETIRED = {
    "xhs_api": "已停用：本项目不再外接第三方接口，"
               "小红书改用 xhs_page（页面通道）或 xhs_cdp（MediaCrawler）",
}
PRECISIONS = {"exact", "approx", "missing", "unsupported"}
SOURCES = {"api", "page", "shot", "user"}
# `api` 保留在枚举里只为读旧记录（2026-12-07 接口通道停用前采的那批）。
# 新记录不得再标 api：小红书两个 collector 与微信都各有检查在拦。
METRICS = ["likes", "collects", "comments", "shares", "reads"]

# notes 里必须出现「来源通道」的说法（任一即可）
# notes 里必须出现「来源通道」的说法（任一即可）。
# 单写「页面」不算——太泛，等于没写。要能指认是哪条通道。
TAG_CHANNEL = re.compile(
    r"页面通道|页面获取|页面内嵌|内嵌数据"
    r"|[Uu][Ss][Ee][Rr][-\s]?[Aa]gent|UA\s*(?:获取|通道)"
    r"|xhs_page|wechat_page|cgiDataNew|__SETUP_SERVER_STATE__|__INITIAL_STATE__"
    r"|xhs-capture|wechat-capture"
    r"|xhs_cdp|[Mm]edia[Cc]rawler|CDP\s*(?:通道|模式)|已登录\s*Chrome"
)
# 把页面通道数据说成「公开」是禁止的
TAG_PUBLIC = re.compile(r"公开|public", re.I)
# 走页面取数的 collector：这批数据来自需要客户端判断才能正常显示的页面。
# xhs_cdp 也算这一类——它复用真实登录态，绕过的同样是「未登录不能看」这道墙。
PAGE_COLLECTORS = {"xhs_page", "xhs_cdp", "wechat_page"}
# 页面通道的授权依据：只有 user_link 被接受
AUTHORIZED_BY = {"user_link", "user_search", "batch_scan", "task_test"}

# 微信侧没有接口可取互动数，只能是截图或口述
WECHAT_SOURCES = {"shot", "user"}


def read_sections(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    cur = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            cur = line[3:].strip()
            out[cur] = []
        elif cur:
            out[cur].append(line)
    return out


def read_kv(lines: list[str]) -> dict[str, str]:
    """读 `- key: value`；去掉行尾的 HTML 注释（模板里用来写说明）。"""
    kv: dict[str, str] = {}
    for line in lines:
        m = re.match(r"^\s*-\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*?)\s*$", line)
        if m:
            value = re.sub(r"<!--.*?-->", "", m.group(2)).strip()
            kv[m.group(1)] = value
    return kv


def read_table(lines: list[str], cols: int) -> list[list[str]]:
    rows = []
    for line in lines:
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < cols:
            continue
        if set(cells[0]) <= set("-: ") or cells[0].lower() in ("seq", "metric"):
            continue
        rows.append(cells)
    return rows


def check(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    secs = read_sections(text)
    issues: list[dict] = []

    def err(code: str, field: str, detail: str) -> None:
        issues.append({"level": "error", "code": code, "field": field, "detail": detail})

    def warn(code: str, field: str, detail: str) -> None:
        issues.append({"level": "warning", "code": code, "field": field, "detail": detail})

    meta = read_kv(secs.get("标识", []))
    body = read_kv(secs.get("内容", []))
    media_kv = read_kv(secs.get("媒体", []))
    bound = read_kv(secs.get("边界说明", []))

    # >>> TRACE-BEGIN
    _tr().snapshot(path, path.stem)
    _tr().step("parsed-fields", {
        "sections": sorted(secs.keys()),
        "标识": meta, "内容": body, "媒体": media_kv, "边界说明": bound,
    })
    # <<< TRACE-END

    # ── 1. 枚举 ──
    platform = meta.get("platform", "").strip()
    if not platform:
        err("missing-required", "platform", "必填：platform 为空")
    elif platform not in PLATFORMS:
        err("bad-enum", "platform", f"platform 只能是 {' / '.join(sorted(PLATFORMS))}")

    for key in ("note_id", "url", "captured_at"):
        if not meta.get(key, "").strip():
            err("missing-required", key, f"必填：{key} 为空")

    status = meta.get("capture_status", "").strip()
    if not status:
        err("missing-required", "capture_status", "必填：capture_status 为空")
    elif status not in STATUSES:
        err("bad-enum", "capture_status", f"capture_status 只能是 {' / '.join(sorted(STATUSES))}")

    collector = meta.get("collector", "").strip()
    if not collector:
        err("missing-required", "collector", "必填：collector 为空")
    elif collector in COLLECTORS_RETIRED:
        err("collector-retired", "collector", COLLECTORS_RETIRED[collector])
    elif collector not in COLLECTORS:
        err("bad-enum", "collector", f"collector 只能是 {' / '.join(sorted(COLLECTORS))}")

    # ── 2. collector 与 platform 匹配 ──
    if platform and collector:
        if platform == "xiaohongshu" and not collector.startswith("xhs_"):
            err("collector-mismatch", "collector", f"platform 是小红书，collector 却是 {collector}")
        if platform == "wechat" and not collector.startswith("wechat_"):
            err("collector-mismatch", "collector", f"platform 是微信，collector 却是 {collector}")

    # ── 内容必填 ──
    author = body.get("author", "").strip()
    if not author:
        err("missing-required", "author", "必填：author 为空")
    elif re.match(r"^(gh_|phacct_)", author):
        err("author-is-id", "author", "author 填的是公众号 ID，应填昵称")

    st = body.get("service_type", "").strip()
    if st and st not in ("8", "1", "0"):
        err("bad-service-type", "service_type", "service_type 只能是 8 / 1 / 0")

    # ── 3~4. 媒体表 ──
    media = read_table(secs.get("媒体", []), 6)
    mc = media_kv.get("media_count", "").strip()
    if not mc:
        err("missing-required", "media_count", "必填：media_count 为空")
    elif not mc.isdigit():
        err("bad-media-count", "media_count", "media_count 应为整数")
    elif int(mc) != len(media):
        err("media-count-mismatch", "media_count",
            f"media_count 是 {mc}，媒体表有 {len(media)} 行")

    if media:
        seqs = []
        for row in media:
            seq, kind, url = row[0], row[1], row[2]
            note = row[5] if len(row) > 5 else ""
            if not seq.isdigit():
                err("bad-seq", "媒体", f"seq「{seq}」不是数字")
                continue
            seqs.append(int(seq))
            if kind not in ("image", "video"):
                err("bad-kind", "媒体", f"seq {seq} 的 kind「{kind}」只能是 image / video")
            if not url and "下载失败" not in note:
                err("media-no-url", "媒体", f"seq {seq} 没有 url，也没写「下载失败」")
        if seqs and seqs != list(range(1, len(seqs) + 1)):
            err("seq-not-continuous", "媒体", f"seq 应为 1..{len(seqs)} 连续，实际 {seqs}")

    # >>> TRACE-BEGIN
    _tr().step("media-table", {
        "row_count": len(media),
        "declared_media_count": mc,
        "rows": [{"seq": r[0], "kind": r[1], "width": r[3] if len(r) > 3 else "",
                  "height": r[4] if len(r) > 4 else "",
                  "note": r[5] if len(r) > 5 else ""} for r in media],
    })
    # <<< TRACE-END

    # ── 平台特定的媒体规则 ──
    # 原先这里卡过 `xhs_api` ＋ media_count > 1（接口没有 imageList）。
    # 该通道 2026-12-07 停用后，collector 校验会先报 `collector-retired`，
    # 这条分支永远不会命中，故移除；页面通道的 `media_count` 规则在下方。

    # 页面通道的落地要求：两个平台同一口径，不能只约束小红书。
    #
    # 触发条件的差别是有原因的：
    # - `xhs_page` / `wechat_page` 只在 media_count > 1 时才需查——单图可能
    #   只是接口给的封面，没走页面。但 `xhs_cdp` 不一样：整条记录（标题、
    #   正文、互动数）都来自复用登录态的 CDP 会话，哪怕只有 1 张图也同样
    #   绕过了登录墙。所以它**不设 media_count 门槛**。
    page_channel_scope = (
        collector == "xhs_cdp"
        or (collector in PAGE_COLLECTORS and mc.isdigit() and int(mc) > 1)
    )
    if page_channel_scope:
        notes = bound.get("notes", "")
        ok_channel = bool(TAG_CHANNEL.search(notes))
        if not ok_channel:
            err("notes-missing-channel", "notes",
                f"collector 是 {collector}，内页图来自页面通道，notes 必须写明来源通道"
                "（如「内页图经页面通道获取」），并说明只用于用户指定的那条链接")
        # 把换 UA 取来的数据说成「平台公开数据」是明确禁止的
        if TAG_PUBLIC.search(notes) and not ok_channel:
            err("notes-as-public", "notes",
                "notes 把页面通道数据描述成「公开」，它来自需要客户端判断才能正常显示的页面")
        # 页面通道只允许针对用户给的那一条链接，不该有搜索词
        if meta.get("keyword", "").strip():
            warn("page-has-keyword", "keyword",
                 f"collector = {collector} 却填了搜索词「{meta['keyword']}」。"
                 "页面通道只用于用户指定的单条链接；有搜索词说明它可能来自批量遍历")
        # 授权依据：把「只在用户明确要求时才走」落成可校验字段
        auth = meta.get("authorized_by", "").strip()
        if not auth:
            err("missing-authorized-by", "authorized_by",
                f"collector 是 {collector}（页面通道），必须填 authorized_by = user_link，"
                "证明这条链接是用户点名给的")
        elif auth not in AUTHORIZED_BY:
            err("bad-authorized-by", "authorized_by",
                f"authorized_by「{auth}」不在白名单内，只能是 "
                f"{' / '.join(sorted(AUTHORIZED_BY))}")
        elif auth != "user_link":
            err("page-channel-needs-user-link", "authorized_by",
                f"authorized_by 是 {auth}，页面通道只接受 user_link。"
                "用户给了关键词不等于授权逐条抓页面；搜出来的结果要用页面通道补图，仍须用户点名")

    # 微信截图通道不可能有多页内页图——只在截图里是看不到第 2 页的
    if platform == "wechat" and collector == "wechat_shot" and mc.isdigit() and int(mc) > 1:
        err("wechat-shot-multipage", "media_count",
            f"collector 是 wechat_shot（只有截图），media_count 却是 {mc}；"
            "内页图只能从页面取，请核对 collector")

    # ── 5~7. 互动表 ──
    metrics = read_table(secs.get("互动", []), 4)
    seen: dict[str, tuple[str, str, str]] = {}
    for row in metrics:
        name, value, prec, src = row[0], row[1], row[2], row[3]
        if name not in METRICS:
            err("bad-metric", "互动", f"未知指标「{name}」")
            continue
        seen[name] = (value, prec, src)

    for name in METRICS:
        if name not in seen:
            err("metric-missing", "互动", f"缺少 {name} 行（取不到也要写，标 unsupported）")
            continue
        value, prec, src = seen[name]
        if prec not in PRECISIONS:
            err("bad-precision", "互动", f"{name} 的精度「{prec}」不合法")
            continue
        if src not in SOURCES:
            # missing / unsupported 都表示「这项没有值」：
            # unsupported 是平台不提供，missing 是这次没取到。两者来源都无意义，允许留空。
            if not (prec in ("missing", "unsupported") and not src):
                err("bad-source", "互动",
                    f"{name} 的来源「{src}」不合法；只有标记 missing / unsupported 且无值时才可留空，"
                    "其余情况必须写 api / page / shot / user")
                continue
        # 值必须是非负整数或空
        if value and not re.fullmatch(r"\d+", value):
            err("bad-value", "互动",
                f"{name} 的值「{value}」应为非负整数或空。"
                "平台显示的「10万+」「1.2万」「24.8K」要按下限换算成 100000 / 12000 / 24800，"
                "原始写法记到边界说明的 notes 里（note-contract.md §三）")
        # 精度与值的一致性
        if prec in ("missing", "unsupported") and value:
            err("precision-value-conflict", "互动",
                f"{name} 标 {prec} 却有值「{value}」，二者矛盾")
        if prec in ("exact", "approx") and not value:
            err("precision-value-conflict", "互动", f"{name} 标 {prec} 却没有值")
        # 未验证来源不得标 exact-verified 以外的问题：值只能是参考。
        # `value.isdigit()` 不能省：上面 bad-value 已经报错，但报错不等于可以
        # 拿它去 int()。写成「10万+」时 int() 抛 ValueError，整个校验器崩掉，
        # 用户拿到的是 traceback 而不是那句本来已经写好的可照抄的提示。
        if prec == "approx" and value.isdigit() and int(value) < 10000:
            warn("approx-suspicious", "互动",
                 f"{name} 标 approx 但值只有 {value}，约数通常出现在 1 万以上，请确认原始显示")

    # >>> TRACE-BEGIN
    _tr().step("metrics-table", {
        "declared_rows": len(metrics),
        "parsed": {k: {"value": v[0], "precision": v[1], "source": v[2]}
                   for k, v in seen.items()},
        "missing_metrics": [m for m in METRICS if m not in seen],
    })
    # <<< TRACE-END

    # ── 微信：来源与校验标记 ──
    if platform == "wechat":
        for name, (value, prec, src) in seen.items():
            if prec in ("missing", "unsupported"):
                continue  # 没有值，来源无意义
            if src not in WECHAT_SOURCES:
                err("wechat-source", "互动",
                    f"微信侧 {name} 的来源是 {src}，只能是 shot / user（接口取不到）")
            # 截图读出的 0 需要人工确认：底部栏不显示数字时页面会兜底渲染成 0
            if value == "0" and prec == "exact" and src == "shot":
                warn("zero-needs-confirm", "互动",
                     f"{name} 记为 0；请确认截图上真的写着 0，而不是没有显示数字"
                     "（未显示应记 missing）")
        verified = bound.get("metrics_verified", "").strip().lower()
        if verified not in ("false", "否"):
            err("wechat-verified", "metrics_verified",
                "微信侧互动数未经接口校验，metrics_verified 必须为 false")

    # ── xhs_page：接口通道停用后，小红书侧不存在「已校验」的互动数 ──
    # 原先这条只对 xhs_cdp 生效，因为 xhs_api 能给出精确整数，xhs_page 也就没人卡。
    # 2026-12-07 接口通道移除后，小红书已无任何精确来源，两个 collector 同一口径。
    if collector == "xhs_page":
        verified = bound.get("metrics_verified", "").strip().lower()
        if verified not in ("false", "否"):
            err("xhs-page-verified", "metrics_verified",
                "xhs_page 的互动数是页面渲染值，不是接口返回值，metrics_verified 必须为 false")
        for name, (value, prec, src) in seen.items():
            if prec in ("missing", "unsupported"):
                continue
            if src == "api":
                err("xhs-page-source", "互动",
                    f"{name} 的来源标成了 api。页面通道取的是页面值，只能标 page")
            if prec == "exact" and value.isdigit() and int(value) >= 1000 and int(value) % 1000 == 0:
                warn("approx-cited-as-exact", "互动",
                     f"{name} 记为 {value}（exact），是个整千数。"
                     "页面通道上万会缩写成「24.8K」这类约数，"
                     "确认这条原始值真是精确整数而不是换算来的")

    # ── xhs_cdp：互动数来自页面渲染，不得当作已校验 ──
    # MediaCrawler 的 liked_count 返回 '1.5万' 这种字符串，不是接口原始整数。
    # 它比页面通道更容易被误当成精确值（中文「万」不显眼），所以单独卡一道。
    if collector == "xhs_cdp":
        verified = bound.get("metrics_verified", "").strip().lower()
        if verified not in ("false", "否"):
            err("xhs-cdp-verified", "metrics_verified",
                "xhs_cdp 的互动数是页面渲染值（如 1.5万），不是接口原始整数，"
                "metrics_verified 必须为 false")
        for name, (value, prec, src) in seen.items():
            if prec in ("missing", "unsupported"):
                continue
            if src == "api":
                err("xhs-cdp-source", "互动",
                    f"{name} 的来源标成了 api。CDP 通道取的是页面值，只能标 page")
            # 整千数配 exact 是「约数被当精确值」的典型形态
            if prec == "exact" and value.isdigit() and int(value) >= 1000 and int(value) % 1000 == 0:
                warn("approx-cited-as-exact", "互动",
                     f"{name} 记为 {value}（exact），是个整千数。"
                     "CDP 通道上万会缩写成「1.5万」这类约数，"
                     "确认这条原始值真是精确整数而不是换算来的")

    # ── reads 必须是 unsupported ──
    if "reads" in seen:
        value, prec, _ = seen["reads"]
        if prec != "unsupported" and value:
            warn("reads-claimed", "互动",
                 "两平台都取不到阅读量，reads 有值请说明来源")

    # ── 9. 日期先后 ──
    pub, cap = body.get("published_at", "").strip(), meta.get("captured_at", "").strip()
    if pub and cap:
        d1 = re.match(r"(\d{4}-\d{2}-\d{2})", pub)
        d2 = re.match(r"(\d{4}-\d{2}-\d{2})", cap)
        if d1 and d2 and d1.group(1) > d2.group(1):
            err("date-order", "published_at", f"发布时间 {d1.group(1)} 晚于采集日 {d2.group(1)}")

    # ── 10. failed 时的字段 ──
    if status == "failed":
        if body.get("title", "").strip():
            err("failed-has-title", "title", "capture_status 为 failed 却填了标题，二者矛盾")
        if mc.isdigit() and int(mc) > 0:
            warn("failed-has-media", "media_count", "capture_status 为 failed 却有媒体，请确认")

    # ── 8. 清洗残留（note-contract.md §三之二）──
    ZERO_WIDTH = "\u200b\u200c\u200d\ufeff"
    for field, value in (("title", body.get("title", "")),
                         ("body", body.get("body", "")),
                         ("tags", body.get("tags", "")),
                         ("author", author)):
        if not value:
            continue
        n = sum(value.count(c) for c in ZERO_WIDTH)
        if n:
            err("zero-width", field,
                f"{field} 含 {n} 个零宽字符（U+200B 等），会让比对和统计静默失效；"
                "归一化时应删除")
        if "\\x0a" in value:
            err("escaped-newline", field,
                f"{field} 含字面量 \\x0a，应转成真实换行")
        if re.search(r"&(?:lt|gt|amp|quot|#\d+);", value):
            err("html-entity", field,
                f"{field} 含未解码的 HTML 实体，desc 是两层编码，需先解 \\x26 再 unescape")

    tags = body.get("tags", "")
    if tags:
        if "#" in tags:
            err("tags-has-hash", "tags", "tags 不应带 # 号")
        if re.search(r"@\S+", tags):
            err("tags-has-mention", "tags", "tags 里混进了 @提及，应从正文移除而非计入标签")
        # 标签里出现 HTML 碎片，说明「先抽标签后去标签」的顺序错了
        if re.search(r"[<>\"=;]|</a|<a\s", tags):
            err("tags-html-debris", "tags",
                f"tags 含 HTML 碎片（如「{tags[:40]}」），原因是先去标签再抽话题；"
                "正确顺序：解 \\x26 → unescape → 去标签 → 再抽 #话题")

    # 正文里也不应残留标签与实体
    b = body.get("body", "")
    if b and re.search(r"</?[a-zA-Z][^>]*>", b):
        err("body-html", "body", "body 里残留 HTML 标签，说明去标签没做或顺序不对")

    # >>> TRACE-BEGIN
    _tr().step("issues", {"count": len(issues), "items": issues})
    # <<< TRACE-END

    return {
        "file": str(path),
        "platform": platform,
        "capture_status": status,
        "media_count": int(mc) if mc.isdigit() else None,
        "issues": issues,
        "errors": sum(1 for i in issues if i["level"] == "error"),
        "warnings": sum(1 for i in issues if i["level"] == "warning"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="笔记记录契约检查")
    ap.add_argument("refs", nargs="+", type=Path, help="一个或多个 note-*.md")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    # >>> TRACE-BEGIN
    ap.add_argument("--trace", action="store_true",
                    help="开发期：把输入、中间态与报告写入 _trace/（也可设 IMAGE_PASSAGE_DEBUG=1）")
    # <<< TRACE-END
    args = ap.parse_args()

    # >>> TRACE-BEGIN
    global _TRACE
    _TRACE = make_trace("contract", ",".join(p.name for p in args.refs), args.trace)
    # <<< TRACE-END

    reports = []
    for p in args.refs:
        if not p.exists():
            print(f"找不到文件：{p}", file=sys.stderr)
            continue
        reports.append(check(p))

    if not reports:
        return 1

    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
    else:
        for r in reports:
            print(f"文件：{r['file']}")
            print(f"  平台：{r['platform'] or '—'}　状态：{r['capture_status'] or '—'}　媒体：{r['media_count']}")
            if not r["issues"]:
                print("  没有发现问题。")
            for it in r["issues"]:
                tag = "错误" if it["level"] == "error" else "提醒"
                print(f"  [{tag}] {it['field']}：{it['detail']}")
            print(f"  错误 {r['errors']}，提醒 {r['warnings']}")
            print()

    # >>> TRACE-BEGIN
    _TRACE.finish(reports if len(reports) > 1 else reports[0])
    # <<< TRACE-END

    return 1 if any(r["errors"] for r in reports) else 0


if __name__ == "__main__":
    sys.exit(main())
