---
name: image-passage
description: >-
  Plan and produce image-plus-text carousel posts (图文笔记) for Xiaohongshu 小红书
  and WeChat 贴图号 at 3:4: topic verification, template and visual style
  selection, page-by-page images via the environment's native image tool or a
  user-configured image API, optional reusable characters, and
  publish copy (title, body, tags, first comment) with QA. Use when the user wants a 小红书/贴图 post or carousel, only
  a plan, only the title and body copy, to edit or regenerate one page, to set up
  their account profile, or to build a reusable account character.
license: MIT
compatibility: >-
  Works in any agent that can read files. Checks need Python 3.9+.
  Optional: Pillow (image fitting, masking and preview sheets), ffmpeg (video),
  tesseract with chi_sim (OCR), an OpenAI-compatible
  image or transcription API configured in .env.
metadata:
  version: "0.8.0"
  repository: "https://github.com/chans-gh/Image-Passage-IP"
  language: "zh-CN"
title: "图文策划与出图"
summary: "小红书 / 微信贴图号整套图文的策划、出图、文案与质检"
read_when:
  - 用户要做小红书或微信贴图号图文、套图、轮播图、单图笔记
  - 用户说「用 SOP 做」、只策划、只写标题正文、生成或修改某一页
  - 用户要设置账号配置，或建立、使用可复用的账号角色
---

# Image Passage：图文策划与出图

把一句话、一段经历或一堆素材，做成一套可以直接发布的 3:4 图文：**策划 → 逐页出图 → 标题正文标签与首条评论 → 质检 → 如实交付**。

最终交付四项，顺序固定：**标题、正文（末尾附标签）、图片、首条评论**。

本文件是总览。细则在 `references/`，按阶段**需要时再读**，不要一次全部读入。

## 不可覆盖的原则

任何配置、授权和用户要求都不能覆盖：

1. **不虚构**来源、亲测、经历、数据、官方结论、评论和用户反馈。明确标注的示例可以用，但不能改称真实证据。
2. **如实报告**：不把未完成说成已完成；免确认授权不说成用户看图确认过；无法检查的页写「未经视觉检查」；**没有看图证据不得写「通过」**——`qa.md` 缺「看图：是｜<看到什么>」时，`pass` 不成立；封面 P01 还要有三行「第一视角」（缩略图 3 秒 / 抓眼 / 代入），只写「未填」「通过」不算看过，`gate` 会拦。
3. **素材保真**：真实截图和照片的关键文字、数值、状态不被改变；需要保真的素材以**参考图**方式交给生图模型，并明确要求原样嵌入、不重画。
4. **一页一图**：每张正式图片只对应一页；不用多页拼版、合集裁切冒充单页。
5. **信息隔离**：生成某一页时，只把这一页的规格单、风格锁和参考图交给出图环节。
6. **密钥安全**：KEY 只放在用户自己的 `.env`；不要求用户在对话里发 KEY，不打印、不写进任何文件。
7. **权利与隐私**：截图中的个人信息先遮挡；他人肖像、作品、角色需要授权；不仿制知名 IP。
8. **平台上限**是外部硬约束（当前：标题 20 字、正文 800 字、图片 15 张、标签 8 个，见 `references/platforms/`），不能被配置覆盖。

## 路径约定

- `<skill>`：本技能目录（本文件所在目录）。脚本：`python3 <skill>/scripts/xxx.py`。
- 工作区：当前目录下的 `image-passage-work/`（`.env` 的 `IMAGE_PASSAGE_WORKDIR` 可改）。
  - `profile.md`：账号长期配置（可选）
  - `_assets/characters/`、`_assets/style-refs/`、`_assets/library/`：跨项目资产
  - `<项目名>/`：每个项目一个目录（见下文「项目文件」）
- `.env`：放在当前目录或工作区，模板是仓库根目录的 `.env.example`。

## 阶段总览

| 阶段 | 做什么 | 读 | 命令 |
|---|---|---|---|
| ⓪ 初始化 | 没有 profile 时给四个选择（直接开始 / 快速设置 / 完整设置 / 从已有内容提取）；用户直接提需求就跳过 | `onboarding.md` | `workspace.py init` |
| ① 接收输入 | 归一化进 `inputs.md`，标用途和可信度；文档、音视频先提取。**选题不默认走爆款路径**：用户说了原创／不用参照／只策划就直接推进，没说且需要选题或封面钩子时只问一次「要不要先看同类笔记」，默认推荐先出候选表并说明采集代价（`workflow.md` §四 ①之二）。**决定要看同类才核前置条件**：微信参照 Q1＋Q2，小红书内页图 Q4–Q8。有参照的笔记按 `note-contract.md` 归一成 `note-record.md`，再跑 `check_note_record.py`。**接着过爆款判定闸门**：`check_viral.py` 按 CES 判是不是爆款，结论为 `not_viral` / `undecided` 时不拆 | `inputs.md`、`prerequisites.md`、`workflow.md`、`xhs-capture.md`、`mediacrawler-capture.md`、`wechat-capture.md`、`note-contract.md`、`viral-detection.md` | `workspace.py new <项目名>`、`workspace.py prereq`、`extract_input.py`、`collect_via_mediacrawler.py`、`check_wechat_ref.py`、`check_note_record.py`、`check_viral.py` |
| ② 有效配置 | 逐字段取值：当次 ＞ 已确认 ＞ profile ＞ 项目默认 | `workflow.md` 第二节 | — |
| ③ 出图能力 | 判断能不能生图、能不能看图、能不能接收参考图，确定路线和质检方式 | `render-routing.md` | `env_check.py --can-generate … --can-see … --reference-support …` |
| ④ 范围判断 | 完整套图 / 只策划 / 只文案 / 单页 / 修改 | `workflow.md` 第三节 | — |
| ⑤ 价值与核实 | 场景、问题、核心观点；R、I；核实事实；横切属性。**有参照时先跑拆解骨架**，骨架跑完出 `note-brief.md` 并按六节填完（`build_brief.py` 只填能确定性推出的部分，其余留 TODO），**未填完不进 ⑥** | `content-templates.md` 第一、二节、`note-analysis.md`、`note-brief.md` | `build_brief.py`、`check_note_brief.py` |
| ⑥ 策划与文字 | **有参照时先读 `note-brief.md`**：画面构成与画面锚点只从它来，`plan.md` 只管文案、版式关系与素材安排。选 T、F、**H（按承诺类型选，`content-templates.md` §5.1）**、V、视觉母题、C；每页 L、E；**先定一个主承诺**（`promise-chain.md`），再由它推开封面与标题：封面答三问（给谁／得到什么／凭什么信），标题分前中后三段；**铺 `copy.md` 再写**（`workspace.py doc <项目> copy`）：标题、正文、标签、首条评论。**完整套图在此等待确认** | `content-templates.md`、`visual-system.md`、`copywriting.md`、**`promise-chain.md`**、`note-brief.md`、`workflow.md` 第五节 | `workspace.py doc`、`check_copy.py`、**`check_promise.py`**、`check_style_lock.py` |
| ⑦ P1 与风格锁 | 生成封面；确认后**铺 `style-lock.md` 再写**（`workspace.py doc <项目> style-lock`）：13 项参数、描述版、精确版 | `page-generation.md`、`visual-system.md` 第五节 | `workspace.py doc`、`palette.py resolve` |
| ⑧ 逐页生成 | 规格单（**含对象数量与载体**）→ 编译 → **查提示词** → 生成 → **按底面选模式处理角标** → 导入 → 质检 → 采用 / 阻塞。页码不画在图上：底部留 12% 安全带，由 `strip_watermark.py --mode band` 写进底栏 | `page-generation.md` 第二、三、六节、`prompt-recipes.md` §1.1／§1.2 | `workspace.py page / import-image / adopt / block`、`call_image_api.py`、`strip_watermark.py`、`check_prompt.py`、`check_copy.py --spec-dir` |
| ⑨ 文案复核 | 按已采用的图核对文案；无矛盾则同步 | `copywriting.md` | `check_copy.py` |
| ⑩ 复核交付 | 发布前清单；`workspace.py gate` 总检（未看图即不可交付）；交付报告写明质检方式。**交付形态：四项（标题／正文含标签／图片顺序／首条评论）在对话里给全文，只给文件路径算未交付**；用户要 Word 时再导出 `.docx`（四项＋`final/` 图），用宿主文档能力，不加脚本依赖 | `qa-checklist.md` 第 I、J 节、`workflow.md` 第七节 | `workspace.py gate`、`status` |
| ⑪ 存为默认 | 问一次是否把本次选择存进 profile | `onboarding.md` 第四节 | — |

**默认的两个确认节点**（完整套图）：确认策划与全部文字、确认 P1。F1 单图只确认策划。用户说「直接出」「不用确认」时按授权执行，并在报告里写「授权采用」。

## 按任务的快速路径

| 用户说 | 从哪开始 | 交付 |
|---|---|---|
| 「帮我做一套关于……的图文」 | ⓪ → ⑩ 全流程。**不默认看同类笔记**；需要选题或封面钩子时只问一次（`workflow.md` §四 ①之二） | 标题、正文、图片、首条评论 |
| 「做一篇微信图文」（未提参照） | ① 先问一句有没有爆款链接＋截图，再 ② → ⑩ | 同上；给了参照则多一份 `inputs/wechat-ref.md` |
| 「照这个爆款做」（附链接，任一平台） | ① 采集 → 归一成 `note-record.md` → `note-analysis.md` 拆骨架 → ⑥ 按骨架排页（给 1 主方案＋1 备选，各标依据页与 H／C 编号） | 同上，页数误差 ≤±1 |
| 「先看同类笔记」（未给链接） | ① 核前置条件 → `--type search` 出候选表（不排序、不带互动数）→ 用户点名 1 条 → detail | 候选表；选定后同上 |
| 「只策划」「先别出图」 | ① → ⑥ | `plan.md`（不写 `copy.md`） |
| 「只写标题和正文」 | ① → ⑤ → ⑥ | 标题、正文、首条评论（标为「文案版本」） |
| 「做一张……」（单图） | F1：⑥ 策划确认后直接出图 | 标题、正文、1 张图、首条评论 |
| 「改第 3 页的……」 | 读 `state.json`，只改 P03 | 新版本 v(N+1) |
| 「继续」「接着做」 | 读 `state.json`，从未完成的页继续 | 剩余页 |
| 「看一下 P3 的提示词」 | 打开 `pages/P03/prompt.md` | — |
| 「设置账号」「以后都用……」 | `onboarding.md` | 更新 `profile.md` |
| 「做一个账号角色」 | `characters.md` | 角色资产包 |

## 采集与分析：两层分开

平台之间的差异只存在于采集层；**拆解与重组写一遍，两个平台共用**。

```
采集层（平台各自实现，互不调用、互不 fallback）
  xhs-capture.md          小红书：页面通道有内页图，默认不启用；接口通道已停用
  mediacrawler-capture.md 小红书第二条：CDP 复用已登录 Chrome，内页图全、互动数约数
  wechat-capture.md       微信：走页面＋截图，有全部内页，互动数靠读数
        │  归一化
        ▼
契约层  note-contract.md        templates/note-record.md
        │  字段统一、缺失值四态、来源标注
        ▼
分析层  note-analysis.md        页序拆解 → 元素分析 → 骨架 → 重组
        │  不感知平台、不发请求、不回读页面
        ▼
交接层  note-brief.md           templates/note-brief.md
        │  固定六节范式，只放本条数据；不含归纳、编号、建议
        ▼
生成层  阶段⑤ 价值核实 → 阶段⑥ 策划与文字
```

**交接层为什么单独一层**：每篇文章的数据都不同，但承载它的表格是同一张。字段固定，内容全部来自本条。拆解报告里可以有人类可读的归纳（六问、可复用方法），**那些不进规格**——生图只需要「这页画什么、写哪几个字」。归纳混进去，生图会产出模板而不是这条内容的视觉化。

**三条边界**：采集层不输出契约以外的字段，也不夹带平台判断；分析层缺字段只标缺口、不自行补抓；两个平台的采集实现互不调用，一方失败不自动换另一方。

**必须承认的不对称**：小红书拿得到全部内页、拿不到精确互动数（页面值，`metrics_verified = false`）；微信拿得到全部内页、互动数只能来自截图。契约统一的是**叫什么、怎么标**，不是「一定都有」——所以拆解深度分 A（有内页）/ B（仅封面）/ C（不可拆）三档，由 `media_count` 决定。

**已停用的第三方接口通道（`xhs_api`）**：2026-12-07 起本项目不再外接接口，该通道整体移除，记录里出现即报 `collector-retired`。**连带后果是小红书侧从此没有任何精确互动数**，CES 只能是下限，「判定不是爆款」在小红书侧不可达（`viral-detection.md` §六）。要恢复这一档，需要重新引入精确数据来源，不是改个开关。

**页面通道（两个平台都有）**：换 UA 能拿到内页图，代价是互动数变约数、且属规避客户端判断。规则写在 `xhs-capture.md` §二之二、§七 与 `wechat-capture.md` §3.2。**默认不启用**；真要走，记录里 `authorized_by` 必须是 `user_link`（用户点名了这一条），由 `check_note_record.py` 强制校验。

**小红书第二条：MediaCrawler（`xhs_cdp`）**：走 CDP 复用本机已登录 Chrome，内页图全、互动数是页面值（`1.5万` 这类约数）。数据与 `xhs_page` 平级，选它的理由是稳定性而非精度。`--type detail` 出契约记录，`--type search` **只出候选表、不进契约**（批量搜索直接入契约等于 `batch_scan`）。规则见 `mediacrawler-capture.md`。

## 出图：两条路线，一种构成

- **路线**（`render-routing.md`）：`native`（环境自带的多模态生图能力，例如 GPT 系列、混元等自带 gen 的模型）/ `api`（`.env` 配置的 OpenAI 兼容图片接口）。按**能力**判断，不按模型名。两者都不具备时是 `none`：只交付策划和文案，并说明怎样才能出图。P1 采用时锁定，中途不换。
- **整图生成**：一页的画面和全部文字由生图模型一次性画出（`page-generation.md` 第二节）。不再有「模型画底图、代码叠文字」，也没有纯排版的页面。
- **保真素材**：真实截图和照片以**参考图**方式传入，提示词明确要求原样嵌入、不重绘，生成后逐项核对。生图工具不支持参考图时（`reference_support = no`），含素材的页**不能出图**，要在策划阶段说明。
- **白盒**：每页先写 `pages/PNN/spec.md`，再编译成 `prompt.md`。默认不在对话里展示提示词，但文件始终保存。

## 项目文件

```
image-passage-work/<项目名>/
├── inputs/            用户素材副本、转写稿、关键帧
├── inputs.md          素材清单：用途、可信度、权利
├── plan.md            整篇策划与逐页策划
├── style-lock.md      风格锁：13 项参数、描述版、精确版
├── state.json         机器可读状态：前置条件、配置、渲染、锚点、授权、每页进度
├── pages/PNN/         spec.md、prompt.md、vN.png、qa.md
├── final/             采用版本 P01.png … PNN.png
└── copy.md            发布文案（第六阶段成稿，出图后同步）
```

继续或修改项目时，**先读 `state.json` 和 `plan.md`**，不依赖对话记忆。

## 脚本

全部在 `<skill>/scripts/`，依赖见 `requirements.txt`（`pip install -r requirements.txt`）。

| 脚本 | 作用 |
|---|---|
| `env_check.py` | 环境能力检查，给出路线和质检方式建议；`--scenario wechat-ref\|xhs-cdp` 逐项报出前置条件缺哪一项（`checks.prerequisites`），登录态等查不了的标「需人工确认」 |
| `workspace.py` | `init` / `new` / `doc` / `prereq` / `render` / `page` / `import-image` / `adopt` / `block` / `state` / `status` / `list`（`new` **只铺 `plan.md`、`inputs.md`、`state.json`**，其余模板用 `doc <项目> copy\|style-lock\|character\|note-brief` 到那一步再铺——提前建空壳会被后续会话读成「这一步已做」；`state` 写 `state.json` 的字段并同步 `updated` 与 `log`；`render` 一次写全渲染路线并按能力推 `qa_mode`；`prereq` 登记前置条件清单，`status` / `gate` 把未确认项报成阻塞） |
| `extract_input.py` | `doc`（pdf、docx、pptx、xlsx、csv、html…）/ `frames` / `audio` / `transcribe` |
| `fetch_xhs.py` | 小红书取数。默认**只解析短链**拿 noteId 与 `xsec_token`，不请求笔记页；加 `--allow-page-channel` 才取内页图（用户须点名了这条链接） |
| `fetch_wechat.py` | 微信图文取数：标题、正文、页数、内页图、话题。不带 Cookie；互动数不在范围内（微信不下发） |
| `collect_via_mediacrawler.py` | 调 MediaCrawler 采集。`--type detail` 出契约记录（`xhs_cdp`），`--type search` 只出候选表（标题、类型、页数、封面、链接；**不带互动数、不排序**）不进契约。需 Chrome 勾选远程调试，**连接时还要在弹框点「允许」** |
| `adapt_mediacrawler.py` | 把 MediaCrawler 写出的 jsonl 映射成契约格式。只读文件、不发请求，可与上一行分开用 |
| `palette.py` | 颜色名 → HEX（`resolve` / `list`） |
| `call_image_api.py` | 调用图片 API（文生图 / 参考图编辑），适配为 3:4；`--dry-run` 预览请求 |
| `image_tools.py` | `fit` 适配画幅 / `mask` 遮挡隐私 / `sheet` 预览拼图 / `info` |
| `strip_watermark.py` | 处理生图工具烧在右下角的「AI生成」角标，**同时负责写页码**。模式按底面选，不是按轻重：纯平色底用 `fill`、纸纹／材质底用 `band`、近白底可能两者都失效。**选错只能重出图**（`fill` 抹掉角标后 `band` 再也探测不到）。报「未识别到角标」只是探测没命中，必须放大人工确认，不能当通过。页码用 `--mode band --start N --total M` 写进底栏；`--band-top` 让同套图底栏等高。规则见 `page-generation.md` §3.1／§3.2 |
| `ocr_check.py` | OCR 核对图上文字与规格单（需要 tesseract＋chi_sim） |
| `check_copy.py` | 发布文案检查（标题、字数档、标签、首条评论、封面文案、合规词）；`--plan` / `--spec-dir` 检查逐页图上文字；`--count` 统计字数 |
| `check_promise.py` | **承诺链检查（封面与标题强制，正文只建议）**。查主承诺是否写了、封面三问与 P01 四字段是否齐、标题前中后三段是否齐且中段有实词、**后段有没有在复述中段**、封面有人物时表情与情绪基调是否写了（**只写「微笑」「自然」这类词按 flat 报错**）、**钩子是否落在承诺类型的常用集合里**（只提醒）；正文只提醒（承诺词有没有呼应、首句有没有接住）。旧版模板降级为提醒，`--strict` 升 error。**通过只说明结构完整，不等于封面抓眼——抓不抓眼只能看图，且要在 `qa.md` 留下「第一视角」三行**（`workspace.py gate` 校验，见 `promise-chain.md` §三之二） |
| `check_style_lock.py` | 风格锁检查（**出图前的前置条件，刻意不并入 `gate`**）。查描述版是否仍是模板占位句、字数是否 80～160、读不读得出底色与密度、13 项参数是否填满、第 4 与第 7 项合计是否够 4 类可视化元素、精确版 HEX 格式。**「没填」用与 `templates/style-lock.md` 逐字比对判定**，不靠猜占位符；第 13 项是通用文字规范，与模板一致算正确填写。带 `--plan` 时把「参照视觉基调」「承接与放弃」原文贴出来供人工对照，不做语义判断 |
| `check_prompt.py` | 提示词检查（**编译出 `prompt.md` 之后、出图之前**）。只查一件事：**声明了序号角标却没写角标里放什么**（`badge-no-content`）。实测这种提示词会让模型自己编词（「先一」「再一」）或把整句正文塞进色块，块宽随之参差。判据是**全文**——序号值写在第 3、5 层也算写了（真实提示词就是这样）。默认只提醒，`--strict` 升 error。**不查块宽**，理由见脚本内注释 |
| `check_wechat_ref.py` | 微信参照笔记记录检查（必填字段、链接与作者口径、互动数口径、页序完整性）；不抓页面、不读截图 |
| `check_note_record.py` | 笔记契约检查（枚举、媒体表一致性、互动精度与来源、清洗残留、平台特定规则）。页面通道记录还查 `authorized_by` 是否 `user_link`、`notes` 是否写明来源通道、有没有包装成「公开数据」、有没有搜索词；跨平台共用，不抓取 |
| `check_viral.py` | **爆款判定（拆解前的闸门）**。按 T1 浏览量 → T2 CES → T3 同批相对 → T4 不可判定 逐级判；`--batch` 给同批记录以启用相对判定，`--force` 走用户强制拆解，`--md` 直接生成可粘贴的「爆款判定」小节。退出码 0 表示闸门放行、1 表示关闭。CES = 赞×1＋藏×1＋评×4＋转×4，`关注×8` 因平台不下发而剔除。阈值读 `assets/viral-thresholds.json` |
| `build_brief.py` | 从契约记录与拆解报告合成图文规格骨架：自动填第一节全部、第三节页号与位置、第四节数字、第五节缺口、第六节平台约束；**第二、三（本页说什么/图上文字）、五（处理）、六（画面锚点）留 TODO**，因为必须看图或做判断 |
| `check_note_brief.py` | 图文规格检查：六节是否齐、页数是否等于 `media_count`、每页图上文字是否逐条列出、数字是否标出处、缺口是否落到影响；并拦截混进规格的**分类编号、归纳语气、风格建议** |
| `check_note_analysis.py` | 结构拆解检查。**先查闸门**：有没有「爆款判定」一节、结论是否在白名单、判为 `not_viral`/`undecided` 却仍输出页序或骨架（`decomposed-without-viral`）。再查：深度与 media_count 是否矛盾、页序连续性与角色白名单、依据是否只有尺寸、是否裸引未校验互动数、**是否把 approx 当精确值引用**、**没有判定节却拿互动数判热度**。多条（只给 `--record`）：混排已校验/未校验、按未校验数排序、跨平台数值比较。要配合契约记录一起查 |
| `strip_debug.py` | 生成不含调试代码的发布版：`--all --out dist` 剥离所有 `# >>> TRACE-BEGIN` 块并**不复制** `_trace.py`；`--verify --record … --analysis …` 在临时目录比对剥离前后 stdout 与退出码，并确认 `--trace` 开关已消失、不再生成 `_trace/` |

脚本不可用时（例如环境不能运行 Python），按 references 的规则手工完成，并在报告里说明哪些检查没有执行。

### 开发期追踪

`check_note_record.py` 与 `check_note_analysis.py` 支持 `--trace`（或环境变量 `IMAGE_PASSAGE_DEBUG=1`），
把输入副本、解析中间态、逐项检查结果与最终报告写到 `_trace/<时间>-<阶段>-<pid>/`：

```
inputs/     输入原件副本 + 元信息（路径、字节数、sha256）
steps/      按序号排列的中间态 JSON
report.json 最终报告
log.txt     带相对时间的行日志
manifest.json  本次追踪索引
```

**默认关闭，关闭时不建目录、不写文件、不改 stdout**；追踪提示走 stderr，`--json` 输出始终是纯 JSON。
密钥与形似密钥的串会被抹掉，但 `sha256` 这类校验和原样保留。

发布版用 `strip_debug.py --all` 生成，剥离后不含 `_trace.py`、不含调用点、也不接受 `--trace`。
`strip_debug.py --verify` 会比对剥离前后的 stdout 与退出码，并对同一份输入确认行为一致。

## 参考文件索引

| 文件 | 何时读 |
|---|---|
| `references/workflow.md` | 每个项目开始时；确认、授权、变更、交付格式 |
| `references/onboarding.md` | 首次使用、设置或更新账号配置 |
| `references/inputs.md` | 收到文件、图片、链接、音视频，或多种素材组合 |
| `references/prerequisites.md` | 首次进流程、要采集或要换通道时：按场景列出要用户逐项核对的前置条件 |
| `references/note-contract.md` | 采集完成后统一格式；任何平台的数据进来都要先过这里 |
| `references/viral-detection.md` | **拆解前必读**：先判是不是爆款。判定链 T1～T4、CES 公式与关注项剔除、阈值与可信度、四种结论、六种不可判定情形 |
| `references/note-analysis.md` | 过了闸门才读：拆结构、找元素、重组新内容；不区分平台 |
| `references/note-brief.md` | 要交给生图了：固定六节范式，只放本条数据，不含归纳 |
| `references/xhs-capture.md` | 小红书取数：页面通道（有内页图，默认不启用）；接口通道已停用 |
| `references/mediacrawler-capture.md` | 小红书第二条通道：MediaCrawler CDP，detail 出契约、search 只出候选表、回退陷阱 |
| `references/wechat-capture.md` | 微信图文要参照爆款时：问什么、收什么、怎么校验、页序怎么写 |
| `references/content-templates.md` | 选 D、R、I、T、F、H，安排页面角色 |
| `references/visual-system.md` | 选 V、L、C、E；写风格锁；配色字体；素材保真 |
| `references/copywriting.md` | 写标题、正文、标签、首条评论；合规 |
| `references/promise-chain.md` | **写封面与标题前读**：一个主承诺、五处承接；封面 3 秒三问、第一眼（缩略图与色彩四项）、人物表现力与强度、标题前中后三段；哪些项脚本能查、哪些只能看图，以及看图必须留下的三行记录 |
| `references/page-generation.md` | 出图前；每页的流水线；修改与失败处理 |
| `references/render-routing.md` | 判断路线；配置 `.env`；参考图门槛 |
| `references/prompt-recipes.md` | native / api 写提示词 |
| `references/characters.md` | 启用或建立账号角色 |
| `references/qa-checklist.md` | 每页生成前后；发布前 |
| `references/platforms/*.md` | 平台上限和发布注意事项 |

## 交付报告（简版）

完成或中断时按 `workflow.md` 第七节：先按顺序给出标题、正文、图片、首条评论，再报告交付了什么（页数、文件位置）、确认与授权情况、**质检方式（visual / script+ocr / unchecked）与未质检页号**、未完成和待补的项、需要用户核实的事（事实、素材权利）。交付前跑一次 `workspace.py gate`；不通过就不交付，先按 `qa-checklist.md` 第 J 节人工抽查。最后问一次是否把本次选择存为账号默认。
