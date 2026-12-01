# Changelog

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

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
