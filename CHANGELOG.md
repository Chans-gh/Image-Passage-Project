# Changelog

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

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
