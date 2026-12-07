# Changelog

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

## [0.9.1] - 2026-12-07

### 新增：互动数的展示兜底（显示 0，判定仍记 missing）

取不到点赞 / 收藏 / 评论 / 分享时，之前导出的 `"value": null`——终端打印是 `None（missing）`，下游拿去做数值运算会 `TypeError`。现在补了一层**只服务展示与导出**的兜底。

先做了实测：5 类空值形态（四项全空、值是 `—` / `N/A`、值有精度空、互动整节缺失、`metrics_verified` 缺失）× 3 个校验脚本，15 组零崩溃。所以这次要解决的不是「算崩了」，是「`null` 传出去会崩」。

导出结构变成：

```json
"likes": {"value": null, "precision": "missing", "display": 0, "display_filled": true}
```

- `display`：可直接求和、画图、排序的数字，缺失为 `0`。
- `display_filled`：`true` 表示这个 0 是兜底来的。真 0 赞带 `false`——**两者必须能分辨**，否则等于把「没看到」写成「是零」。
- `value` / `precision` 原样保留，判定与审计只认这一份。

终端输出同步：缺失项显示 `0（未取到，按 0）`，不是光秃秃一个 `0`。

### 决定：兜底不覆盖 CES 判定

原始需求是「一律按 0 处理」。照做会让一条什么都没取到的笔记 `CES = 0×1 + 0×1 + 0×4 + 0×4 = 0`、四项「齐全」，`0 < 1000` 直接判 `not_viral`，闸门关闭、拒绝拆解——**把「看不到」说成「不火」**，比不判更糟。这与 `关注×8` 剔除而非置零是同一条理由。

所以只兜底展示与导出，判定侧维持 `missing`（下限）。实测改动前后五个判定用例结论完全一致，空值记录仍走 U1 / U2 / U3。

同步：`_note.py`（`metric_display` / `display_fill`）、`adapt_mediacrawler.py`、`fetch_xhs.py`、`note-contract.md`（新增 §三之一）、`viral-detection.md` §九（新增一行禁令）、`AGENTS.md` 镜像表。

## [0.9.0] - 2026-12-07

### 新增：爆款判定成为拆解的前置闸门

此前分析层不判热度：「这是爆款」被明确拒绝当作结论（`note-analysis.md` §七之二）。这套规则的问题不是判断错了，而是**根本没判**——用户拿一条笔记来，流程直接开始拆，值不值得拆从来没被回答过。

现在改为**先判后拆**，两个平台共用一条判定链，判据只有一个 CES：

```
CES = likes×1 + collects×1 + comments×4 + shares×4        阈值 1000
```

- **`references/viral-detection.md`（新文件）**：判定链 T1 浏览量 → T2 CES → T3 同批相对 → T4 不可判定；四种结论 `viral` / `not_viral` / `undecided` / `forced`；不可判定细分为 U1～U6；判定可信度由「数据分量」与「阈值分量」取较小者。
- **`assets/viral-thresholds.json`（新文件）**：阈值与权重的唯一存放处。每条必须带 `basis` / `source` / `verified_on` / `confidence`，缺一项即失效；`threshold: null` 表示「尚无可用阈值」而不是 0。
- **`scripts/check_viral.py`（新文件）**：跑判定链。`--batch` 启用同批相对判定，`--force` 走用户强制拆解，`--md` 直接生成可粘进 `note-analysis.md` 的小节。退出码 0 表示闸门放行、1 表示关闭。
- **`templates/note-analysis.md`**：新增「爆款判定」八个固定字段，置于「输入」之前。
- **`note-analysis.md`**：新增 §零 判定闸门——结论不是 `viral` / `forced` 时，页序、元素、骨架、重组四节全部不执行。§七之二 改为「过了闸门之后，『爆款』这个标签就没用了」，避免闸门与可迁移性判定互相替代。
- **`check_note_analysis.py`**：新增 `no-viral-verdict` / `bad-viral-verdict` / `no-viral-channel` / `no-viral-basis` / `bad-viral-confidence` / `no-verdict-reason` / `forced-not-marked` / `verdict-forced-conflict` / `decomposed-without-viral` 九个检查码；`heat-from-metric` 的语义从「一律禁止」改为「没有判定节时禁止」——判定链成了唯一被授权的判断入口。
- **`workflow.md`**：① 之二 改写（候选表阶段仍然不判热度，判爆款发生在挑中之后），新增 ① 之三 判定闸门。

### 决定：`关注×8` 从 CES 中剔除，而不是置零

用户给的原始公式含「关注×8」。两平台都不下发单篇关注/涨粉数（小红书接口无此字段，微信无单篇关注数），在契约里属于 `unsupported`（平台不提供）而非 `missing`（这次没取到）。

两种处理后果完全不同：**置零**会让每一项 CES 都变成下限，永远只能确认「是爆款」、无法判定「不是」；**剔除并记明理由**则在小红书四项齐全时得到确定值，可以判 `not_viral`。选后者，并要求输出里写明「follows×8 已剔除」，不让用户以为公式算全了。

### 现实限制：微信侧多为下限

微信底部栏通常只有「赞 / 分享」，收藏多数不显示、留言常未开，所以微信的 CES 多数是下限——**只能确认是爆款，说不出「不是爆款」**。四项恰好齐全时才能判 `not_viral`。这一条写进了 `viral-detection.md` §2.2.1、§六，以及交付话术。

附带效果：CES 给了微信一条可用的绝对量线，此前微信除「10万+」外没有任何判定依据。

### 同步

`SKILL.md`（阶段表 ①、脚本表、参考索引）、`README.md` / `README.en.md`（特征列表）、`AGENTS.md`（仓库地图与镜像表两行）、`wechat-capture.md`（原先「本技能不判断热度」「不承诺判断是不是爆款」两处改为指向新规则）、`note-contract.md` §七（「不用契约字段表达是不是爆款」的理由改为「判据在判定层」，规则本身不变）。

**阈值出处**：`1000` 记 `author-calibrated`——权重由作者于 2026-12-07 指定，阈值锚定第三方「赞藏评 ≥ 1000 即爆文」口径（三个皮匠报告），四项权重全为 1 时 CES 等于赞藏评，两线在纯点赞构成下重合。CES 在公开资料里有多种全称与两套权重，无一引到平台官方文档，因此不称其为平台标准。

### 修复：同批相对判定会把脚本打崩

`t3_relative` 用 `next(...)` 在可比样本里取本条，**本条被过滤条件挡在外面时直接抛 `StopIteration`**。最现实的触发条件是本条 `metrics_verified = false`、而同批其余记录已校验——混合批次里一跑就崩。

现在改为取不到就返回 `None` 并附一条提醒，判定退到 T4 报 `U5`。理由：**「比不出高低」不等于「不火」**，而崩溃会让人以为脚本坏了，反而看不出真实含义是「这一条没有可比的同批样本」。

## [0.8.1] - 2026-12-04

### 新增：多条 `--id` 的边界口径

`--id` 支持逗号分隔多条，但此前没定义「一次采几条算合规」。查了上游才确认边界必须落在来源而不是条数上：脚本把 `--id` 原样传给 MediaCrawler，上游在 `cmd_arg/arg.py:356` 按逗号 `split` 成列表，逐个采——**这在机制上就是「一组链接的批量遍历」，与 `batch_scan` 同一条代码路径**，脚本没有能力分辨这一组是用户点的还是自己拼的。

`mediacrawler-capture.md` 新增 §4.2，给出四行判断表与三条硬规则：

- 用户自己贴了 3 条并说「都看一下」→ 允许；用户说「把候选全采了」→ 先告知这 N 次访问都记在他账号上，并确认他看过；**agent 把候选表 URL 拼成 `--id`** → 禁止；榜单／话题页／他人表格批量取 → 禁止。
- 最需要防的是第三行：候选表本来就带 `url` 字段，拼一下就能传，一路绿灯产出 `authorized_by = user_link` 的记录，而用户从没见过这些链接。**候选表的 `url` 是给用户核对用的，不是给 agent 复制粘贴用的。**
- 多条必须拆成多条独立记录（N 条笔记 → N 个 `note-*.md`），不得把多条笔记的图合并成一条，否则 `note_id` 与 `pages[]` 的对应关系断开，拆解与授权追溯都失效。
- 明确写明**这条不可由脚本校验**，不为「看起来严谨」加假检查——判据在对话里发生过什么，脚本看不到。

同步：`note-contract.md` §2.1.1 补一段判据（「每条都点得上名」而非「条数少」）；`mediacrawler-capture.md` §七 增两行（agent 代拼 `--id`、合并多条记录）。

### 新增：`collect_via_mediacrawler.py` 参数表

`mediacrawler-capture.md` §3.1。九个参数逐个说明取值、默认值与影响面：`--type` / `--id` / `--keywords` / `--platform` / `--login` / `--home` / `--timeout` / `--skip-cdp-check` / `--json` `--out`。并指出 `--type` 与 `--id`／`--keywords` 互斥，**所以不可能「先搜一遍顺手把结果全采了」**——要采必须另起一次 detail，那次的 `--id` 从哪来正是 §4.2 要回答的问题。

原 §3.1「从 JSON 到 `note-record.md`」顺延为 §3.2。

## [0.8.0] - 2026-12-04

### 新增：小红书第三条采集通道 MediaCrawler

- **小红书第三条采集通道：MediaCrawler** `references/mediacrawler-capture.md`。走 CDP 复用本机已登录 Chrome，`collector` 记 `xhs_cdp`。**数据与 `xhs_page` 平级**——内页图全、互动数是页面值（`1.5万` 这类约数），没有精度优势；选它的理由是稳定性（URL 签名、`xsec_token` 时效、反爬判断都由上游处理），代价是请求记在用户账号上。
- **`scripts/adapt_mediacrawler.py`**：把 MediaCrawler 写出的 jsonl 映射成契约格式。只读文件、不发请求、不 import 上游模块。复用 `_note.parse_count` 按值判精度。
- **`scripts/collect_via_mediacrawler.py`**：子进程调用 MediaCrawler 并自动适配。`--type detail` 出契约记录（`authorized_by = user_link`），`--type search` **只出候选表、不进契约**。
- `note-contract.md` §2.1 增 `xhs_cdp` 枚举，附五档对比表；§2.1.1 改为「`xhs_page` 换 UA、`xhs_cdp` 复用登录态，两者都绕过登录墙」。
- `check_note_record.py`：`xhs_cdp` 归入 `PAGE_COLLECTORS`，四条页面通道约束全部适用；另加两条专属 —— `xhs-cdp-verified`（`metrics_verified` 必须 false）、`xhs-cdp-source`（互动数来源不能标 `api`）。`TAG_CHANNEL` 增 `xhs_cdp` / `MediaCrawler` / `CDP 通道` / `已登录 Chrome`。
- `xhs-capture.md` §一 通道表加第三行；`SKILL.md` 分层图、页面通道段、脚本表、参考索引同步；`templates/note-record.md` 的 `collector` 注释加 `xhs_cdp`；`workflow.md` §一 归属表加 `mediacrawler-capture.md`。

### 新增：从装到跑通与排障

`mediacrawler-capture.md` 原先只回答「这条通道是什么、拿到的数据什么质量」，没回答「怎么装起来」和「挂了怎么办」——照它走，第一次调用会卡在登录态或弹框上，而报错提示指不到真正的原因。补三块：

- **§零 从装到跑通**：七步命令，`clone` → `uv sync` → 写 `.env` → 先在 Chrome 登录 → 开调试口 → `env_check.py --scenario xhs-cdp` → `--type detail` → 归一后跑 `check_note_record.py`。附两个硬前提：`SAVE_DATA_OPTION` 必须是 `jsonl`（改成 csv／db／sqlite 会报「没有产出 contents 文件」，把人往登录态上带），`.venv` 位置固定（脚本靠它定位解释器，装到全局会直接报错）。并写明 jsonl 是累积追加、脚本按 `last_modify_ts` 只留本次新增，所以「共 N 条均为旧数据」不代表读文件失败。
- **§5.1 退出码表**：把脚本里全部分支的出口列成一张表（`0` / `1` 五种原因 / `2` 四种原因 / `3` / `4`），并区分两个最易混的：`3` 是门没开（端口不通，端口检查阶段就拦下，一次请求都没发），`4` 是门开了没让人进（连接被拒，MediaCrawler 已跑起来后静默回退）。拿到 `4` 再去查端口是白费劲。
- **§5.3 登录态失效怎么恢复**：讲清 CDP 的登录态来自用户的 Chrome，不是来自 `COOKIES`——上游 `COOKIES = ""` 为空不影响正常取数，只有 `pong()` 判失败才会走登录流程，而那时空 cookie 必然登不上。恢复只需跑一次 `--login qrcode`，**二维码显示在用户自己的 Chrome 里**（CDP 复用同一 context，不是终端也不是新窗口）；不写这句，用户会盯着终端等一张不会出现的二维码。同时说明 `--login` 是本脚本参数名（传给上游是 `--lt`），`phone` 未开放——手机号登录要收集手机号与验证码，属明确不索取的信息。

`--skip-cdp-check` 的 help 文案同时修正：原写「仅微信需要，微信走纯 HTTP」，而微信本来就不做这项检查，该开关实际是「小红书端口没开也想硬跑」。

### 新增：前置条件清单（按场景生效）

- **`references/prerequisites.md`**：采集与出图前要用户逐项核对的条件，按场景生效。**微信只在「爆款参照／拆解」时要求 Q1 链接＋Q2 底部互动栏截图**，原创、无参照、只策划不列清单；**小红书只设 `xhs-cdp` 一个场景，要内页图（MediaCrawler）时要求 Q4–Q8**（本机电脑、Chrome、已登录、远程调试、`MEDIACRAWLER_HOME`）。
- **小红书接口通道不列清单。** 该路没有可核对的东西——key 是否配由调用报错直接反映；且它目前只有短链解析（`fetch_xhs.py` 不实现接口调用），列一条无法被满足的核对项只会把清单做虚。原先的 Q3 标为停用，编号保留不重编。
- 每个条件固定九项：适用场景、是否必需、获取方式（逐步）、格式／规格、用途、缺失影响、缺失降级、确认方式、隐私与授权边界。
- **首次进流程在对话里输出清单**，只列本场景的条目、一句一项、逐项可勾选；逐项确认后才继续取数。中途换通道只补那一条的清单。

### 新增：选题不默认走爆款路径

- **`workflow.md` §四 ①之二**：按顺序判断，前一条成立就不再往下问 —— ① 用户说了原创／不用参照／只策划 → 直接零参照推进，不问、不给清单；② 没说且需要选题或封面钩子 → **只问一次**「要不要先看同类笔记」，两选项并列（先出候选表／直接按素材做），**默认推荐先出候选表**，同时说明采集代价（微信 Q1–Q2、小红书 Q4–Q8）；③ 用户选看同类 → 先核 Q1–Q2 或 Q4–Q8，再跑 `--type search`，产物只是候选表，点名 1 条才走 detail；④ 已有参照 → 给 **1 个主方案＋1 个备选**，每个标明依据来自哪条参照的哪一页、用的哪个 H 或 C 编号。
- 明确禁止三种说法／做法：承诺判断热度、按未校验互动数排序、用互动数给选题下结论。**「爆款方向」「更抓人」这类无法核对的词不写**，`workflow.md` 里给了合格与不合格的对照例子。
- 清单的入口从「开始做图文」改为「决定要看同类笔记」：`prerequisites.md` §一、§三 与 `wechat-capture.md` §一 同步，微信「什么都没给」改为先过选题门再给清单。
- `SKILL.md` 阶段① 与快速路径同步：新增「先看同类笔记」一行，「帮我做一套……」标明不默认看同类。

### 新增：生图角标的处理规则

`page-generation.md` §3.1。native 路线的生图工具会把「AI生成 WORKBUDDY」烧在右下角，与内页底部页码冲突，且交付出去是别人的品牌。规则给出从轻到重的四条路：移页码 → 底栏覆盖 → **不要 inpaint** → **不要裁画幅**。底栏是实测里唯一无副作用的做法（只遮挡、不伪造像素）；三种 inpaint（TELEA／NS／五页中位数遮罩＋纹理迁移）在有方向性纹理的木地板、织物上都会糊成平板或留错位斑，比留着角标更明显。`qa-checklist.md` E 节同步加两条检查：角标必须完整消失或完整被盖、不许出现整块平涂补丁压住正文与标注线。

### 接入点（不只是加文件）

- `workflow.md` ① 增通道选择表：用户给链接要内页图走 `collect_via_mediacrawler.py`，只要标题正文走 `fetch_xhs.py`，给关键词走 `--type search` 出候选表。并写明**未过 `check_note_record.py` 的记录不得进入分析**。
- `SKILL.md` 阶段表 ① 的参考与脚本列挂上 `mediacrawler-capture.md`、`collect_via_mediacrawler.py`。
- `env_check.py` 增 `checks.mediacrawler`：只读探测目录、`.venv`、CDP 端口，**不启动进程**。阶段 ③ 跑环境检查时就知道小红书有没有内页图通道，不必等到取数失败才发现。路径只认 `MEDIACRAWLER_HOME`，不扫盘猜。
- `AGENTS.md` 镜像表增两行（`collector` 枚举 → `check_note_record.py`；MediaCrawler 字段映射 → 两个适配脚本），验证一节增无网适配器检查与 `collect_via_mediacrawler.py` 的三条退出码。
- `INSTALL.md` 可选工具表增 MediaCrawler，写明它在仓库外独立安装、不 vendor、不 patch。
- `README.md` / `README.en.md` 功能与依赖两节同步。
- `templates/state.json` 增 `prerequisites`：`scenario` / `checked_at` / `items` / `note`。每个条目记 `required` 与 `status`。
- `workspace.py` 增 `prereq` 子命令：`--scenario` 定场景并初始化必需项，`--item` + `--status` 记单项结果，只给项目名则打印勾选清单。`status` 显示「已确认 N/M」，`gate` 把未确认项报成阻塞。
- **`unconfirmed` 与 `missing` 都阻塞**，只有 `confirmed` / `waived` / `not-required` 能过。`waived` 必须用 `--note` 写明放弃了什么、走哪条降级。
- `env_check.py` 增 `--scenario`：`checks.prerequisites` 逐项报 `ok` / `missing` / `unknown`。Q1、Q2、Q6 脚本查不了，一律标 `unknown`（打印为 `[?]`），**不冒充通过**。
- `SKILL.md` 阶段①与参考索引、`workflow.md` §一 归属表与 §四①、`xhs-capture.md` §一、`mediacrawler-capture.md` §1.1 同步；镜像表登记到 `AGENTS.md`。

### 已修的真问题：单图记录绕过授权检查

页面通道四项检查原先全部挂在 `media_count > 1` 上。`xhs_cdp` 的整条记录都来自复用登录态的会话，**1 张图与 13 张图一样绕过了登录墙**，却因门槛不触发而带着空的 `authorized_by` 直接过校验。现改为 `xhs_cdp` 不设门槛；`xhs_page` / `wechat_page` 维持原样（单图可能只是接口封面，没走页面）。

### 已修的真问题：配在 `.env` 里的 `MEDIACRAWLER_HOME` 不生效

三处都只读 `os.environ`，而项目里其他配置一律走 `.env`（`_common.load_env()`）。用户在 `.env` 里按文档填了路径，`env_check.py` 照样报「未设置」，`collect_via_mediacrawler.py` 照样找不到目录——**文档说的配置方式和代码认的配置方式不一致**。现改为：`_common.load_env()` 的合并前缀加 `MEDIACRAWLER_`（进程环境变量仍优先），`env_check.py` 与 `collect_via_mediacrawler.py` 都走 `load_env()`；`.env.example` 补上该项。INSTALL 与 README 里的「用环境变量」保持不变，因为它现在两种写法都认。

### 已修的真问题：候选表按点赞降序排

`--type search` 的候选表原为「图文优先、点赞降序」，代码里是 `rows.sort(key=..., -(x["likes"] or 0))`。这与「不按未校验互动数排序」直接矛盾：MediaCrawler 的互动数是页面值（`1.5万` 这类约数），拿它排序就是把约数当精确值用。

现改为：**候选表只给标题、类型、页数、封面、链接，不列互动数、不排序**，保持上游返回顺序（`collect_via_mediacrawler.py` 的 `_search_candidates`）。「图文优先」保留为类型标注，不再作为排序依据。规则写进 `mediacrawler-capture.md` §4.1，并说明「怎么挑由用户决定，agent 不替他选」——这一步没有可自动判定的标准。

### 已修的真问题：Q7 漏了「允许」这一步

勾选 Allow remote debugging、看到 `Server running at: 127.0.0.1:9222` 只是第一步。**第一次建立连接时 Chrome 会弹「要允许远程调试吗？」，必须在 60 秒内点「允许」**——点「取消」或超时不点，连接直接失败；点左边那个「在设置中关闭」是反向操作，会把调试关掉。**勾选框和弹框是两件事，勾完不等于已授权。**

弹框原文是「请求**完全控制**此 Chrome 会话，包括访问您保存的数据、Cookie 和网站数据，**以及前往任意网址**」——授权范围比「读几个数字」大得多。这一点必须说给用户听，同时写明**能力不等于许可**：本技能只取用户点名的那一条公开笔记页，不读密码或 Cookie。

落点（原先只改了前两处，其余是漏的）：

| 位置 | 补了什么 |
|---|---|
| `prerequisites.md` Q7 | 获取方式补第 ④ 步；格式要求改为「监听**且**已点过允许」；缺失影响分清「端口没开 → 退出码 3」与「端口开着没点允许 → 回退，退出码 4」；隐私边界写全弹框原文 |
| `prerequisites.md` §三 | 小红书场景完整清单示例；「守着屏幕」单独成行 |
| `prerequisites.md` §四 | Q7 的 `confirmed` 判据明确为「端口在监听」＋「用户说已点允许」两件同时成立；只有前者就填 `confirmed` 等于把未确认当已满足 |
| `mediacrawler-capture.md` §一 前置成本、§1.1 表格、§五 排查 | 三处都补「允许」；§五 原文写「点『接受』」——**按钮实际是「允许」**，已改；补三种点击结果对照与「点错了怎么办」 |
| `collect_via_mediacrawler.py` | 文档字符串、退出码 3 的提示、退出码 4 的修法提示，全部补上弹框与「允许」（原文两处写「接受」） |
| `env_check.py` | **Q7 从 `ok` 改为 `unknown`**：端口在监听不等于连得上，允许点没点过脚本查不了，报 `ok` 就是把未确认当已满足。详情写「在监听；连接时还需在弹框点『允许』」 |
| `README.md`、`INSTALL.md`、`SKILL.md`、`xhs-capture.md` | 只写「开着远程调试」「勾选」的地方全部补上弹框这一步 |

### 解决的口径冲突：`wechat-capture.md` 原先写「不列清单」

`wechat-capture.md` §二 原先写「不列清单」，与「首次给清单」直接冲突。现改为：**首次进流程给两项清单**，之后单条补件仍用原来的两句话术（只有链接／只有截图），已问过清单就不再重复。

### 核查发现的真缺口：`XHS_API_KEY` 从未被定义

**`XHS_API_KEY` 在此前从未被定义。** `xhs-capture.md` §二 写「鉴权用 `X-API-Key`，值读自本地 `.env`」，但 `.env.example` 没有这一项，`fetch_xhs.py` 也不读它——文档说了一种配置方式，代码和模板都不认。现已在 `.env.example` 补上，`_common.load_env()` 的进程环境变量前缀加 `XHS_`。走接口通道时仍要填，只是它不再作为前置条件清单的一项。

### 通道本身的限制

- **搜索结果不进契约。** 批量搜索的产物直接落成记录等于 `batch_scan`，与 `note-contract.md` §2.1.1 冲突。发现层只出候选表，由人挑出条目再逐条走 detail。
- **作者名是脱敏值。** MediaCrawler 把昵称换成 `昭***柚`、user_id 换哈希，是它防骚扰的有意设计。`author_masked` 如实标出，不得据此做账号识别或跨笔记聚合。
- **图片没有宽高。** `image_list` 只有 URL，`width` / `height` 留空，不按 3:4 猜。
- **CDP 会静默回退。** 上游在 `except` 里直接拉起全新 Playwright 浏览器，日志只有一行 `falling back to standard mode`。回退实例没有用户登录态，本通道的授权前提不成立。`collect_via_mediacrawler.py` 检测到即判失败（退出码 4）。
- **微信侧不接这条通道。** `fetch_wechat.py` 已能取到同样字段，且是纯 `requests`。MediaCrawler 的微信实现没有增量。

### 安全边界（写进清单，不只是文档承诺）

- 不索取密码、Cookie、验证码；Q6 只要「已登录」这个事实，不接触凭据。
- 截图先打码再收；`image_tools.py mask` 可后期遮挡。
- 复用登录态的请求记在**用户账号**上，给对方清单时要说明。
- **页面通道默认关闭的立场不变**：前置条件齐备不等于授权开通，仍须用户点名这一条链接（`authorized_by = user_link`）。
- 密钥只报位数，脚本不打印值。

### 实测

样本 `6ac30af6000000001801241b`（13 图）：`image_list` 13 张全部内页；`liked_count` `'1.5万'` → 15000 `approx`；`collected_count` `'3825'` `exact`；作者 `昭***柚`（脱敏）。两次静默失败已修：微信侧 `tag_list` 未优先使用（6 个话题丢成 0 个）、读取累积 jsonl 时把历史记录当成本次结果（按 `last_modify_ts` 过滤）。

两个平台各跑了一遍端到端（`image-passage-work/实测-低情商清单`、`实测-微信收纳清单`）：小红书 11 图经 CDP 通道取到全部内页，压成 8 页交付；微信贴图号 5 图经页面通道取到 2560×3414 原图，5 页交付。两套都过 `workspace.py gate`。过程中暴露并修掉的真问题记在下面「已修」两条里；角标处理规则就是在微信那套上踩出来的。

## [0.7.0] - 2026-12-04

### 新增

- **统一数据契约** `references/note-contract.md`：平台无关的笔记格式。定义标识 / 内容 / 媒体 / 互动四组字段、缺失值四态（`exact` / `approx` / `missing` / `unsupported`）、来源标注（`api` / `page` / `shot` / `user`）、两平台差异映射，以及归一化检查清单。明确采集层、契约层、分析层、生成层的四条边界。
- **`scripts/fetch_wechat.py`**：微信图文取数。输出 title / author / service_type / published_at / page_count / pages[] / body / tags，`body` 与 `tags` 已按契约清洗。不写项目文件，不取互动数。失败按 `classify_failure()` 分五类（验证码页 / 参数错误 / 已删除 / 限制访问 / 需客户端）。
- **`scripts/fetch_xhs.py`**：小红书取数。**默认只解析短链**拿 noteId 与 `xsec_token`，不请求笔记页；加 `--allow-page-channel` 才取内页图。这个默认是有意的——页面通道属规避访问控制。
- **`scripts/_note.py`**：两平台共用的文本清洗与计数解析。`clean_wechat_desc()` 的清洗顺序在实测中修正过：**必须先清 HTML 标签再切标签段**，否则标签 `style` 里的 `#576b95` 会被当成话题分隔符，抽出 `576b95;">` 这种碎片。
- `note-contract.md` 新增 **`authorized_by`** 字段（§2.1.1）：`user_link` / `user_search` / `batch_scan` / `task_test`，页面通道只接受 `user_link`。这把「只在用户明确要求时才走」从口头约定变成可校验字段。
- 契约 §六 检查清单增第 11、12 项（页面通道四项约束、`wechat_shot` 不得多页）。
- **可复用拆解与重组模块** `references/note-analysis.md`：`页序拆解 → 元素分析 → 结构骨架 → 重组`。不感知平台、不发请求、不回读页面。拆解深度按 `media_count` 分 A（有内页）/ B（仅封面）/ C（不可拆）三档，B 档禁止输出页序。元素分析复用既有 H01～H15、I00～I10、E 类编号，不新造分类。
- **小红书采集实现** `references/xhs-capture.md`：短链解析、接口取数、14 个字段清单、归一化映射、四种降级。明确 `media_count = 1`（接口无 `imageList`）、阅读量 `unsupported`。
- `templates/note-record.md`、`templates/note-analysis.md`：契约与分析产出的落地模板。
- `scripts/check_note_record.py`：契约校验。查枚举、`collector` 与 `platform` 匹配、媒体表行数与 `seq` 连续性、互动五行齐全、精度与值的一致性、微信侧来源必须是 `shot`／`user` 且 `metrics_verified = false`、小红书 `media_count` 不得大于 1；另查清洗残留（零宽字符、字面量 `\x0a`、未解码 HTML 实体、tags 里混入 `#`／`@`／HTML 碎片）。跨平台共用，不抓取。
- `scripts/check_note_analysis.py`：结构拆解校验。**单条**（`analysis` + `--record`）查：深度与 `media_count` 是否矛盾（有内页却标 B／C、仅封面却标 A）、深度 B／C 是否误出页序、页码 `P1..PN` 是否连续、角色是否在 `content-templates.md` 第六节白名单、依据是否只有尺寸或文件名、页数对齐偏差超 ±1 是否写了理由、**分析正文裸引未校验互动数是否随行标注**。**多条**（只给两个以上 `--record`）查：`mixed-verification`（已校验与未校验混排）、`rank-unverified`（按未校验数排序）、`cross-platform-metrics`（跨平台比数值）。这些规则原先只写在 `note-analysis.md` §七，脚本不执行；本次补上，文档与代码对齐。
- `SKILL.md` 新增「采集与分析：两层分开」一节，写明分层图与三条边界；阶段① 挂归一化，阶段⑤ 挂拆解骨架；脚本表与参考索引各增条目。
- `references/wechat-capture.md` 增 §七之二「归一化映射」，说明 `wechat-ref.md` 是采集层原始产物，转成 `note-record.md` 后才交给下游。
- `references/wechat-capture.md` 增 §三之二「从链接取数：怎么取、怎么判」：补上原先缺失的取数实现。含请求方式与 UA 实测对照（浏览器 UA 200／2.9 MB，`curl` 默认 UA 302 到 `wappoc_appmsgcaptcha` 验证码页）、`window.cgiDataNew` 是 JS 对象字面量而非 JSON、`'N' * 1` 手写数字须先规整、字段位置表（含 `nick_name` 与 `user_name` 之别、`create_time` 三处同名）、`desc` 的三层编码、可复制的最小实现、四条失败判定。§九 补三行「不做的事」，其中「默认伪装 UA 抓取」明确交由作者决定。
- **开发期追踪** `scripts/_trace.py`：契约层与分析层可把**输入副本、解析中间态、逐项检查结果与最终报告**落盘，供开发阶段完整回溯。产物目录 `_trace/<时间>-<阶段>-<pid>/`，含 `inputs/`（原件副本 + 字节数与 sha256）、`steps/`（按序中间态 JSON）、`report.json`、`log.txt`、`manifest.json`。开关为环境变量 `IMAGE_PASSAGE_DEBUG=1` 或 `--trace`，**默认关闭时零副作用**（不建目录、不写文件、不改 stdout）；提示走 stderr，保证 `--json` 输出仍是纯 JSON。形似密钥的字段与串会被抹掉，但 `sha256` 等校验和原样保留。
- **发布版剥离** `scripts/strip_debug.py`：`--all` 删除所有 `# >>> TRACE-BEGIN` … `# <<< TRACE-END` 块、不复制 `_trace.py`，产出 `dist/`；`--verify` 在临时目录剥离一份，与原版对同一输入比对 stdout 与退出码，并确认发布版不含调试字样、不再接受 `--trace`、运行后不生成 `_trace/`。当前实测：契约层删 56 行、分析层删 77 行，正常与错误输入共 4 组输出全部一致。
- `check_note_record.py` 与 `check_note_analysis.py` 加 3 处 `_tr()` 调用点（输入快照、解析中间态、结果汇总），业务逻辑零改动。
- `.gitignore` 增 `_trace/` 与 `skills/image-passage/dist/`，调试产物与发布版目录不进版本库。

- `note-analysis.md` 增 §3.1「数得出来的，必须真的去数」：可数事实（层数/格数/个数）必须逐个数，画面小就裁局部放大；数不清写「约 N 个」不写确定数字；慎用「同一角度」「略有变化」这类模糊表述。起因：2026-12-04 重测同一微信样本时，发现首测把**四层抽屉柜写成五层**，而契约校验与分析校验都拦不住这类错误（前者查格式，后者查依据有无描述性文字，都不校验描述内容本身）。

- **`note-analysis.md` §七之二「信息价值判定：不以『爆款』替代分析」**：明确「这是爆款」不是结论而是标签。新增**六问必答**（内容结构／核心观点／受众需求／情绪触发点／传播机制／可复用方法）与**证据三级**（【实证】／【推断】／【不可得】）。其中内容结构、核心观点、可复用方法为关键项，任一拆不出即判「分析价值不足」；其余三项受数据限制允许不可得。新增 §7.2.3 三类硬缺口（无阅读量／无评论／无对照）与 §7.2.5「结构缺口也要写」。
- `templates/note-analysis.md` 增「信息价值」节：六问表（结论＋证据）、结构缺口、可复用方法表、判定四项。
- `check_note_analysis.py` 增第四类检查（`value-*`）：缺「信息价值」节给提醒；六问结论未标证据等级报 `value-no-evidence`；关键项留空报 `value-unanswered`；标不可得却没写缺什么给提醒；用「一般来说／通常」套用外部常识替代材料结论给 `value-generic-claim`；判「不足」未写原因报 `value-verdict-no-reason`。实测三个违规样例（无证据／关键项留空／套话填充）均被拦，正确样例不误报。

- **`note-brief.md` 交接层「图文规格」**：定义交给生图的固定六节范式（源信息／整篇／逐页规格／数字与专名／缺口对生成的影响／生成约束）。核心约定：**范式固定，内容逐条填充**。每篇数据不同，承载它的表格是同一张。规格**禁止**出现分类编号（T01/H05/V03…）、归纳语气（「可复用」「一般来说」「通常」）、对别的内容的评价（「建议采用」「可借鉴」）。归纳仍留在拆解报告的「信息价值」节供人判断，不进生图输入。
- `templates/note-brief.md`：六节落地模板。
- `scripts/check_note_brief.py`：规格检查。查六节齐全、页数等于 `media_count`、页码连续、每页六列齐全（图上文字为空须写「无」）、数字标出处页、缺口落到影响页、画面构成不得写成建议；并拦截三类归纳泄漏（`reusable-code` / `generic-tone` / `advice`）。实测四个反例（混入 T16 编号／「一般来说」／把「应采用极简风」写进画面构成／图上文字漏填）均被拦，真实规格 0 错 0 提醒。
- `SKILL.md` 分层图增「交接层」，并说明为何单独成层：拆解报告可以有归纳，规格只能有本条数据，混进去生图就会产出模板而非这条内容的视觉化。
- `workflow.md` §一 归属表登记 `note-brief.md`。

- `scripts/build_brief.py`：从契约记录与拆解报告**合成规格骨架**。自动填第一节全部、第三节页号与位置（首/中/末）及画面主体与画面构成、第四节数字（标出处页）、第五节缺口清单、第六节平台三项硬约束；**第二、三（本页要说什么/图上文字）、五（处理）、六（画面锚点）留 TODO**，因为这些必须看图或做判断。自动剥掉拆解报告里的修订说明（「（首测误记为五层，已修正）」），它们不属于画面事实。
- `note-brief.md` 增 §三之二「骨架由脚本生成，判断由人补」，列出六节各自的自动/人填界线与理由。
- 实测（微信 `PVktqoWXAIvHYMr9q6sS4w`）：骨架自动填好源信息 7 项、逐页 5 行、数字 7 条、平台约束 3 项，留 25 处 TODO；骨架+人工补全后 `check_note_brief.py` 通过，0 错 0 提醒，证明闭环成立。

### 变更

- 两处「最小实现」代码块从 references 里删掉，改为指向脚本。**同一份代码存两处必然漂移**，文档只留字段位置与坑，实现只有一份。
- 页面通道四项约束由「只对小红书生效」改为**两平台同口径**：检查挂到 `collector in {xhs_page, wechat_page}`，不再只看 `platform`。
- `wechat-capture.md` §3.2.6 失败判定表重写：不再用字节数猜类型。
- `xhs-capture.md` 由「一条通道」改为**两条通道**：新增 §二之二「页面通道：能拿到全部内页图」，含请求方式与四变量实测对照（移动 UA 91,304 B 成功／桌面 UA 37,611 B 跳登录／无 token 23,240 B 跳 404）、`__SETUP_SERVER_STATE__` 与 `__INITIAL_STATE__` 之别（后者含 `undefined`，`json.loads` 失败）、字段位置表、互动数三种写法、`#话题[话题]#` 标签差异、图片「声明原图、实下 1080 宽」、可复制的最小实现、四条失败判定，以及 §七「页面通道的决策」正反两栏。
- `xhs-capture.md` §一、§三、§四、§五、§六 按双通道改口径：`media_count` 由「只能是 1」改为**按 `collector` 分叉**（`xhs_api` 只能 1；`xhs_page` 等于 `imageList` 条数）；§六 首行由「换 UA 伪装去抓内页图」改为「默认启用页面通道」，并写明由作者决定。
- `note-analysis.md` §2.1 由「深度由平台决定」改为「**由采集通道决定**」，补小红书页面通道一行（深度 A）。
- `note-contract.md` §五 补页面通道的字段映射与 `metrics_verified = false`，§六 检查项 8 改为按 `collector` 分叉。
- `SKILL.md` 采集层示意图与「必须承认的不对称」补页面通道例外，参考索引同步。
- `check_note_record.py`：`xhs-media-overclaim` 只在 `collector = xhs_api` 时报错；`xhs_page` 大于 1 改报提醒 `xhs-media-page-channel`，要求写明来源。
- `inputs.md` 第 11 项：微信图文链接改为走 `wechat-capture.md` 的捕获流程，小红书走 `xhs-capture.md`。
- `inputs.md` §五 常见组合增一行「一条微信图文链接＋底部截图 → 拆页参照」。
- `workflow.md` §一 规则归属表登记 `wechat-capture.md`、`note-contract.md`、`note-analysis.md`、`xhs-capture.md`。

### 修复

- **`missing` 的空 `source` 被误判**：原代码只豁免 `unsupported`。`missing` 同样表示「这项没有值」，来源无意义，也应允许留空。微信侧分支同样从「只跳过 `unsupported`」改为跳过 `missing` / `unsupported`。
- **`fetch_wechat.py` 用字节数判验证码页，把「参数错误」误判成被拦**。实测：验证码页约 18 KB，「参数错误」页却有 32 KB。改为按落地 URL 与正文特征判定——否则会把「链接无效」误导成「换 UA 重试」。
- `fetch_wechat.py` 取失败时 `data["bytes"]` 取错层级（顶层无此键），抛 `KeyError`。
- `check_note_record.py` 的 `bad-source` 提示文案把精度名写死成 `exact`，与判断逻辑不符。
- `check_note_record.py` 的 `reads` 行过不了校验：模板里 `reads` 的 `source` 为空、精度为 `unsupported`，而脚本要求 `source` 必须是合法枚举。现允许「精度为 `unsupported` 且来源为空」，其余仍报错。
- 同一处还导致**微信记录必然报错**：微信分支对所有指标都要求 `source` 是 `shot` / `user`，`reads` 作为 `unsupported` 被误拦。现跳过 `unsupported` 行。此前 `templates/note-record.md` 原样填完是过不了校验的。
- **`xhs_page` 的 `notes` 校验只是提示文案，没有真读 `notes`**。原实现无条件发一条「须在 notes 写明来源」，把 `notes` 改成「无」照样只给同一句提醒。现改为真读：缺来源通道说法报错 `xhs-notes-missing-channel`；写成「公开数据」报错 `xhs-notes-as-public`；`xhs_page` 却填搜索词报提醒 `xhs-page-has-keyword`。
- **`check_note_analysis.py` 漏掉约数**：`unverified` 只认 `source` 为 `shot` / `user`，`source = page` 的 `approx` 值不在内。实测在拆解里写「点赞 24800、收藏 12600，明显高于同类」能全绿通过——既把约数当精确值，又拿它判热度。现分三路拦：`approx-cited-as-exact`（引用 approx 值却未标「约 / approx / 下限」）、`heat-from-metric`（用互动数判断热度或排序）、以及把 approx 计入 `unverified-source-present` 的提醒。

### 说明

- **两平台的数据不对称不会被契约抹平**：小红书有互动数无内页图，微信有内页图无接口互动数。契约统一的是字段命名与口径，不是「一定都有」。下游按拆解深度分档处理，不硬凑。
- 微信侧互动数由用户提供截图读取，未经平台接口校验。实测确认：互动数存在于客户端，但不随可分享链接下发；未登录调 `getappmsgext` 返回空。本技能不抓登录态、不存凭据。
- 页序的「依据」必须写看到了什么。**禁止用尺寸、文件名或页数反推内容**——实测中出现过凭记忆写「12 格」而实际是 9 格的情况。
- 参照不改变平台上限、风格锁与字数档；页数对齐允许 ±1，超出要写明理由。
- **端到端实测**（2026-12-04）：用真实微信样本 `PVktqoWXAIvHYMr9q6sS4w`（5 页）跑通采集→契约→分析全链。真实数据暴露两处缺陷并已修：① 微信 `desc` 的话题标签后带 9 个零宽字符 `U+200B`，会让标签比对静默失效；② 清洗顺序若「先抽标签后去标签」，标签会混入 HTML 碎片、正文虚增到 422 字。已在 `note-contract.md` §三之二 写死七项清洗规则，并由 `check_note_record.py` 拦截。
- **JS 兜底假零**：微信页面用 `|| 0` 渲染缺失的互动数，直接取渲染值会得到 `0` 而非空。已写入契约硬规则 2，并对截图读出的 `0` 加提醒。
- **20 页上限的出处找到了**：微信页面脚本自己写着 `window.picture_page_info_list = (…).slice(0, 20)`，即前端本来就只渲染前 20 页。数字不变（仍是 20），但它从「作者设定」变成了「平台自身限制」，`wechat-capture.md` §3.2.3 已记。
- **微信原文的尺寸是原图**：实测 2560×3414，下载后仍是 2560×3414，与小红书「声明 1440×1800、实下 1080 宽」不同，无需按缩放反推。本节样本 5 页全是 3:4（0.7499～0.7501）。
- **小红书页面通道复测**（2026-12-04）：样本 `68ad6d65000000001d00d1ab`，移动 UA 200／91,304 B，桌面 UA 200／37,611 B 跳登录，无 token 200／23,240 B 跳 `/404/sec_*`。**三种结果全是 200**，与微信侧同构。页面通道的 5 张内页图声明 1921×2560、实下 1080×1439，比例 0.7500～0.7504。
- **页面通道的取舍没替作者拍板**：`xhs-capture.md` §七 把支持与反对各列一遍，落地要求四条（只在用户明确要图时走、不批量扫榜、记录标 `xhs_page` 且 `metrics_verified = false`、不包装成公开数据）。微信侧同口径，见 `wechat-capture.md` §九 末行。
- **四条落地要求端到端验证**（2026-12-04）：用真实样本 `68ad6d65000000001d00d1ab` 跑通采集→契约→拆解，两个校验脚本均通过（0 错误）。四条要求各有归属：第 2、3、4 条由 `check_note_record.py` 硬拦并做了正反向测试；**第 1 条（只在用户明确要求时才走）无字段可记，脚本无法验证意图，只能靠规则约束**——这一条如实标为「未覆盖」，不写成已校验。产物在 `image-passage-work/验证-小红书页面通道/`（已 gitignore）。
- **样本是纯实拍型**：5 页全部零文字，只有平台水印「小红书」。页序角色照样判得出来（效果 → 细节 → 细节 → 容量实证 → 本体），但「信息层级」一栏统一记「零文字」而非漏填。这类笔记说明「图上必须有字」不能当通则；`content-templates.md` §六 的「每页最低结构」指的是自建页面，不适用于拆他人实拍帖。
- **微信侧页面通道端到端跑通**（2026-12-04，样本 `PVktqoWXAIvHYMr9q6sS4w`）：5 页、正文 189 字、话题 6 个、`service_type = 8`；5 张内页图 2394×3192～2560×3414，**声明＝实下**。互动数无截图，四项记 `missing`、`reads` 记 `unsupported`，`capture_status = partial`。记录与拆解两个校验均 0 错误。
- **这组样本与小红书那条正好互补**：微信这 5 页里 **2 页有设计文字**（P2 尺寸标注 800/400/980，P3 四行分层说明），其余 3 页纯实拍。拆解时「信息层级」能分出「零文字 / 标注 3 处 / 文字 4 行」三档，说明这一栏该按实际写，不是固定填某个值。
- **页面通道的四条要求此前只对小红书生效**。`check_note_record.py` 的检查挂在 `platform == "xiaohongshu"` 上，微信 `wechat_page` 完全不受约束——这等于微信侧「没上线」。现已改为按 `collector` 判定，两个平台同口径。
- **微信失败页不能靠字节数区分**：验证码页约 18 KB，「参数错误」页 32 KB。凭大小猜会把「链接无效」误导成「换 UA 重试」，白费一轮。`classify_failure()` 改按落地 URL 与正文特征判，实测五类都能分开。

## [0.6.0] - 2026-12-01

### 变更（破坏性）

- `workspace.py adopt` 的 `--qa` 由默认 `pass` 改为 **必填**：不传直接报错。`pass` 不能是默认值，否则「没声明」等于「通过」。可选值 `pass` / `pass-script-only` / `unchecked`；本轮 `qa_mode ≠ visual` 时传 `pass` 会被拒绝。
- `SKILL.md` 不可覆盖原则 2 补「没有看图证据不得写「通过」」：`qa.md` 缺 `看图：是｜<看到什么>` 时 `pass` 不成立。

### 新增

- `templates/qa.md`：逐页质检记录模板，`workspace.py page` 建页时自动铺到 `pages/PNN/qa.md`，默认写「未检查」，并给出 `visual` / `script+ocr` / `unchecked` 三种正确写法示例。
- `workspace.py gate`：交付前总检，页数不齐、未完成、标 `pass` 无看图证据、`qa_mode` 不符即判不可交付（退出码 1）；`--allow-legacy` 供缺少 `qa_checked_at` 的历史项目降级为警告。
- `workspace.py qa_evidence()`：只认 `- 看图：是｜<看到什么>` 这一行，写「否」或描述少于 4 字都不算。校验的是「有没有证据」，不评判描述质量。
- `workspace.py status --strict`：有未看图页时退出码 2；`status` 增质检分布（visual / 仅脚本 / 未看图 / 缺记录）并列出未看图页号。
- `qa-checklist.md` 新增 **J 节「人工抽查」**：`qa_mode ≠ visual` 时的兜底是人的眼睛而不是再问模型一次（ViewImage 可能空返回却写通过），给出「每页 3 分钟五看」与记录表。I 节增 `gate` 通过检查。
- `render-routing.md` 新增「质检方式与交付」对照表：三种 `qa_mode` 各能检查什么、交付时该做什么。
- `env_check.py` 报告增加 `delivery` 块，`qa_mode ≠ visual` 时打印「未做视觉质检：交付前必须逐张人工抽查」。

### 修复

- `workspace.py page` 硬读 `templates/qa.md` 且无存在性检查，模板缺失时抛 `FileNotFoundError` 堆栈；改为明确中文错误提示。
- `workflow.md` 交付报告模板改为 `**质检方式**`、`**未质检页**` 两行必填，并要求交付前跑 `gate`。

### 说明

- 起因：epo2 极致档 `deep-model` 阶段 `ViewImage` 连续 5 次返回「当前模型不支持图像」，子代理仍在 `qa.md` 写「逐字通过」并 adopted 成品。同轮 epo1 另有三档 `qa_mode` 静默降级、脚本全绿却掩盖 10 页图纸缺陷。旧规则只要求「结论：通过」，不要求证明看过图。
- 迁移：存量项目补 `--allow-legacy` 可继续交付，但报告仍需写明质检方式与未看图页号。

## [0.5.0] - 2026-11-16

### 新增

- `visual-system.md` §二 新增「选择轴：五个判据」：主题匹配、信息承载量、**平台与受众审美**、素材条件、账号偏好；写明冲突时平台调性优先，允许拆页、降字数，不允许选一个「正确但不好看」的风格。
- `visual-system.md` §二 新增「正向视觉目标（每个 V 的『必须有』）」：V01–V12 各三条硬指标，负向控制之外给出正向目标。
- `content-templates.md` §七 新增「领域 → 视觉默认（D01–D20）」：候选 V、封面 C、常用 L、合规备注，并区分小红书与贴图号的取法；选题级示例补 D17 保险一例。
- `workflow.md` ⑤ 新增第 5 步「视觉母题」：1 个母题＋3 个可复用图形元素，必须落到封面和至少两个内页，并做可替换性测试；后续步骤顺延。
- `templates/plan.md` 整篇说明新增「视觉母题」「平台调性」两行，逐页模板新增「母题元素」字段。
- `qa-checklist.md` E 节新增三项：主题贴合度、正向视觉目标、平台调性。

### 修复

- `visual-system.md` §二「风格重合」表格被一段正文截断，V04/V06 之后的四行掉出表格；已恢复，段落移到表后。

### 说明

- 起因：一套保险科普图按旧判据（信息量大 → V02）做成研究简报观感，用户反馈「不好看、缺小红书调性」。新判据把平台调性与主题母题前置，避免同类问题。

## [0.4.0] - 2026-11-16

### 变更（破坏性）

- 提示词结构由 8 层改为 **9 层**，并在选定版式 L 之后强制补两块：**【2 风格要求】**（字段：风格／色调／构图／背景）与 **【4 设计要求】**（字段：结构元素／层级／密度／焦点／装饰规则），缺任一块不出图。原第 4–8 层顺次后移为第 5–9 层；`templates/prompt.md`、`characters.md`、`visual-system.md`、`docs/03`、`docs/04` 的层号引用已同步。按旧 8 层写的提示词需按新层序重编。

### 新增

- `visual-system.md` §三：文字量**默认按版式上限的 60～90% 写满**，低于此须在 `plan.md` 写明原因；上限仍不是硬性字数立法，也不是少写的理由。
- `visual-system.md` §五：新增「最低丰富度」——第 4、7 项合计至少保留 4 类可视化元素，第 7 项须列出「结构元素清单」；单项允许填「无」，但不允许整页只剩大字＋底色。描述版须覆盖风格、色调、构图、背景四类信息。
- `visual-system.md` §二：选 V 除主题外还要看信息承载量，大信息量优先 V02／V09／V01。
- `prompt-recipes.md` 第 8 层（禁止）：建议合计 ≤5 条，并注明该层用来防乱造、不用来防单调，风格问题回第 2、4 层解决。
- `qa-checklist.md`：D 节加文字量下限检查；E 节加反向丰富度检查与 V03 偏空提示；G 节加「风格要求／设计要求两块齐备」检查。
- `page-generation.md` §四加「设计要求」字段，§六编译步骤写明两块必带。

### 修复

- `content-templates.md` 的压缩规则原写「适用于所有 T」，会被误用到 F3 及以上，导致内页文字量只用到版式上限的四成左右。现钉死为仅适用 F1、F2。

## [0.3.0] - 2026-11-14

### 变更（破坏性）

- 出图路线精简为两条：`native`（环境自带生图能力）与 `api`（OpenAI 兼容图片接口）。`svg` 路线及其依赖（Playwright／Chromium、系统字体、字体下载）全部移除；两条路线都不具备时为 `none`，只交付策划与文案并说明怎样才能出图。
- 每页只有一种构成方式：**整图生成**——一页的画面与全部文字由生图模型一次性生成。删除 `H`（底图＋HTML 叠加文字）与 `S`（纯 HTML/SVG 排版）。
- 新增能力项 `reference_support`（yes / no / unknown）：生图工具能否接收参考图。需要保真的截图和照片以参考图方式原样传入、不重绘；为 `no` 时含素材的页不能出图。
- `qa_mode` 改为 `visual` / `script+ocr` / `unchecked`；原 `script-only` 并入 `unchecked`（不再有渲染脚本可跑）。
- **确认 1 从「只确认策划」改为「确认策划与全部文字」**：图上文字全文、标题、正文、标签、首条评论在第六阶段一起产出并确认，出图后只做复核与同步（`copy.synced_with_pages`）。原先把正文放在出图之后写，文案不合意时图已经做完，只能返工。

### 新增

- `check_copy.py` 的 `--plan` 与 `--spec-dir`：检查逐页「上图文字」的空文字、占位词与合规用语，并打印每页逐条清单供人工核对。两个都传时会逐页比对两个来源，对不上报 `text-mismatch`。错别字与繁简混用无法用词表可靠检出，仍需看图或人工核对。
- `workspace.py` 的 `state <项目> <字段> <值>`：写 `state.json` 的一个字段并同步 `updated` 与 `log`。确认、锁定、同步这类状态变更都走它，避免审计记录漏记。

### 移除

- 文件：`assets/css/base.css`、`assets/fonts.json`、`scripts/render_page.py`、`scripts/fetch_fonts.py`、`references/html-recipes.md`、`templates/page.html`、`templates/page-compose.html`、`templates/tokens.css`、`examples/demo/`。
- 依赖：`playwright`（`requirements.txt`）；`.env` 的 `IMAGE_PASSAGE_FONT_DIR`。
- 规则：`visual-system.md` 的「风格 × 渲染路线」「版式 × 渲染路线」两张适配表、L 表的 CSS 类列、E 表的实现列；`prompt-recipes.md` 的「H 页的底图提示词」整节。
- `palette.py` 的 `tokens` 子命令与字体／字号参数；`env_check.py` 的 Chromium 与字体检查。

### 变更

- 保真素材的打码时机明确为「交给生图模型**之前**」。
- 字体改为只写「字体感」，不再指定字体文件，避免要求复现商用字体字形。
- `examples/demo/copy.md` 改为 `examples/copy-sample.md`，只作 `check_copy.py` 的基线。
- 变更边界补充「改动图上文字或发布文案里的事实、数据、结论」需重新确认。
- 对话里的策划精简版从「每页一行」改为「每页文字块」，图上文字必须逐字列出。
- `docs/00`–`docs/03` 按现行模型清理：不再描述 `svg` 路线、`H` / `S` 构成方式、渲染依赖与旧的文案时机，设计文档与实现保持一致。
- `docs/source-v3.1/`（V3.1 原始规则归档，9 个文件）整体删除；`README`、`AGENTS.md`、`llms.txt` 里的指向说明同步移除。

### 说明

- **未新增任何字数上限**。单页文字量仍只按 `visual-system.md` 第三节的 L 口径作参考，信息表达优先于迁就模型。

## [0.2.0] - 2026-10-30

### 新增

- 首条评论：每篇默认交付一条由账号自己发出的首条评论（`copywriting.md` 第十四节）；`copy.md` 模板新增小节；`check_copy.py` 检查是否填写、长度（默认 ≤150 字）和合规用语。
- 最终交付固定为四项：标题、正文（末尾附标签）、图片、首条评论（`copywriting.md` 第十二节、`workflow.md` 第七节）。
- `workspace.py status` 检查页数是否超过平台图片上限。
- `INSTALL.md`：写给 AI 的安装步骤（Claude Code、Codex、WorkBuddy、其他 Agent），含依赖、字体、自检和卸载；README 增加「让 AI 帮你装」。
- 专家头像改为作者提供的形象（不在 MIT 授权范围内）。

### 变更

- 平台上限由作者确认，小红书和微信贴图号统一：标题 20 字、正文 800 字、图片 15 张、标签 8 个（`assets/platforms.json`、`references/platforms/*.md`）。
- F5 长套改为 11～15 张。
- 诱导互动词表增加加微信类导流用语。
- 快捷提示改为直白说法：「帮我做一套小红书图文」「只策划，先不出图」「只写标题、正文和首条评论」。
- README 说明 G / H / S 三种构成方式的含义。

## [0.1.0] - 2026-10-29

首个版本：由 V3.1 SOP 迁移重构。

### 新增

- Agent Skill `skills/image-passage/`：`SKILL.md` 总览，13 份 references，12 个项目模板。
- 三种使用方式：Claude Code 插件（`.claude-plugin/`）、Codex（`agents/openai.yaml`）、WorkBuddy 专家（`.codebuddy-plugin/`、`agents/image-passage.md`）。
- 按能力分流的出图路线：`native` / `svg` / `api`；每页构成方式 G / H / S。
- 页面规格单 → 提示词 / HTML 的白盒流程，全部存档。
- 可选的首次设置（四种开场）与 `profile.md`，结束时询问是否存为默认。
- 输入归一化 `inputs.md`：文档提取、音视频转写（可选接口）、ffmpeg 抽帧。
- 可选的账号角色：用户上传，或用提示词模板生成设定图、表情组、动作图。
- 脚本：`workspace.py`、`render_page.py`、`call_image_api.py`、`image_tools.py`、`palette.py`、`check_copy.py`、`extract_input.py`、`ocr_check.py`、`fetch_fonts.py`、`env_check.py`。
- 资产：75 个颜色名、8 款 OFL 中文字体、平台预设、`base.css` 版式与组件。
- 5 页演示 `examples/demo/`（svg 路线）。

### 移除

- 原 SOP 中创作者本人的 IP 角色信息。角色功能改为通用、默认不启用。

### 待核实

- 小红书、微信贴图号的标题、正文、标签、图片数上限（`assets/platforms.json` 标为未核实）。
