# 笔记数据契约：平台无关的统一格式

采集方式按平台各自实现，**采集之后统一成这一份格式**。后续拆解、分析、重组只读契约，不读原始页面，也不判断数据来自哪个平台。

本文定义字段、缺失值、精度与来源标注。**这是唯一的数据格式定义来源**，其他文件只做映射，不重新定义。

## 一、分层与边界

```
采集层（平台各自实现，互不调用）
  xiaohongshu     references/xhs-capture.md
  wechat          references/wechat-capture.md
        │
        │ 归一化：各平台把自己的产物映射成契约字段
        ▼
契约层（本文件）
  templates/note-record.md       一条笔记一个文件
  scripts/check_note_record.py   校验字段与口径
        │
        ▼
分析层（可复用，不感知平台）
  references/note-analysis.md    页序拆解 / 元素分析 / 结构骨架 / 重组
        │
        ▼
生成层
  阶段⑤ 内容价值 → 阶段⑥ 策划与文字
```

**三条边界**：

| 边 | 规则 |
|---|---|
| 采集 ↛ 分析 | 采集层不得输出契约以外的字段，也不得在字段里夹带平台判断（如「这条应该算爆款」） |
| 分析 ↛ 采集 | 分析层不得再发起请求、不得回读页面、不得因为缺字段而自行补抓 |
| 平台 ↛ 平台 | 小红书实现与微信实现互不调用、互不 fallback。一方失败不自动换另一方 |

**为什么要这层**：两个平台的取数方式完全不同（一个走接口、一个走页面＋截图），但**下游要做的事是同一件**——拆结构、找元素、重新组装。把差异挡在契约外面，下游才能只写一遍。

## 二、字段

字段名固定，用下划线小写。**新增字段只能追加，不改已有名字。**

### 2.1 标识

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `platform` | 枚举 | 是 | `xiaohongshu` / `wechat` |
| `note_id` | 字符串 | 是 | 平台内唯一标识；微信为链接末段，小红书为 `workId` |
| `url` | 字符串 | 是 | 可回访的地址 |
| `captured_at` | 日期 | 是 | 采集日期 `YYYY-MM-DD` |
| `capture_status` | 枚举 | 是 | `ok`（全取到）/ `partial`（部分取到）/ `failed`（取不到） |
| `collector` | 枚举 | 是 | `xhs_api` / `xhs_page` / `xhs_cdp` / `wechat_page` / `wechat_shot` |
| `keyword` | 字符串 | 否 | 采集时用的搜索词，用于分组对照 |
| `authorized_by` | 枚举 | 页面通道必填 | 谁要求的这次采集，见 §2.1.1；其余情况可留空 |

**`collector` 五个取值的差别**：

| 取值 | 平台 | 走什么 | 内页图 | 互动数精度 |
|---|---|---|---|---|
| `xhs_api` | 小红书 | 第三方结构化接口 | 只有封面 | 精确整数 |
| `xhs_page` | 小红书 | 笔记页内嵌数据，换移动 UA | 全部 | 约数 |
| `xhs_cdp` | 小红书 | 复用本机已登录 Chrome（CDP） | 全部 | 约数 |
| `wechat_page` | 微信 | 公众号页面 | 全部 | 无（平台不下发） |
| `wechat_shot` | 微信 | 用户截图 | 只有 1 张 | 读数，仅参考 |

`xhs_page` 与 `xhs_cdp` 的**数据等价**（都是页面值、都有全部内页图），分成两档是因为**取数方式不同**：前者换 UA，后者用真实登录态。混标会让「这条到底怎么来的」查不清。选择依据见 `mediacrawler-capture.md` §一。

#### 2.1.1 `authorized_by`：页面通道的授权依据

页面通道（`xhs_page` / `xhs_cdp` / `wechat_page`）拿到的都是**需要客户端判断才正常显示**的页面数据——`xhs_page` 换 UA 过判断，`xhs_cdp` 直接复用本机登录态。两条路都绕过了「未登录不能看」这道墙，所以**都必须能证明是用户点名要的这一条**，否则就是擅自抓取。这一项就是那句话的记录。

| 取值 | 含义 | 页面通道是否接受 |
|---|---|---|
| `user_link` | 用户在对话里直接给了这条链接 | ✅ 唯一接受的值 |
| `user_search` | 用户给了关键词，由本技能自己搜出这条 | ❌ 不接受——用户没点名这一条 |
| `batch_scan` | 批量遍历、榜单扫描的产物 | ❌ 明确禁止 |
| `task_test` | 仅为验证脚本而采集，不进入内容生产 | ❌ 不接受，但允许在测试项目里单独标 |

**规则**：`collector` 为页面通道且 `media_count > 1` 时，`authorized_by` 必须是 `user_link`，否则报错。这条把「只在用户明确要求时才走」从口头约定变成可校验字段。

`user_search` 为什么也不行：用户说「帮我找收纳类的爆款」是授权搜索，不是授权逐条抓页面。搜出来的结果要用页面通道补内页图，仍须用户点名。

**一次采多条时，`user_link` 的判据不是「条数少」而是「每条都点得上名」。** 用户自己贴了 3 条并说「都看一下」，3 条都是 `user_link`；agent 从候选表拼出 20 条一次性传进去，一条都不成立。判断方法：这个 `--id` 里的每一项，用户能不能在对话里对上号。对不上就是 `batch_scan`，不是 `user_link`。细则见 `mediacrawler-capture.md` §4.2。

不是页面通道时这一项留空即可；填了也不参与任何判断，只是备忘。

### 2.2 内容

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `title` | 字符串 | 是 | 原样，含标点与表情 |
| `body` | 字符串 | 否 | 正文纯文本；去标签、去 HTML 实体、保留换行 |
| `tags` | 字符串 | 否 | 话题词，逗号分隔，不带 `#` |
| `author` | 字符串 | 是 | 昵称，不是 `gh_` / `phacct_` 这类 ID |
| `published_at` | 字符串 | 否 | 发布时间；页面给两份就写互相校验后的值 |
| `service_type` | 枚举 | 否 | 微信专用：`8` 贴图号 / `1` 公众号图片消息 / `0` 其他。小红书留空 |

### 2.3 媒体

以表格记录，**顺序即页序**：

| 字段 | 说明 |
|---|---|
| `seq` | 序号，从 1 开始，连续 |
| `kind` | `image` / `video` |
| `url` | 可直链下载的地址，完整保留 query |
| `width` / `height` | 声明尺寸；实际尺寸不符要在备注写 |
| `note` | 备注，如「封面」「仅封面」「下载失败」 |
| `media_count` | 媒体总数，必须等于表格行数 |

**媒体数量是平台差异最大的一项**，见 §五。

### 2.4 互动

以表格记录，每行一个指标，**每个值都要带精度和来源**：

| 指标 | 含义 |
|---|---|
| `likes` | 点赞 / 喜欢 |
| `collects` | 收藏 |
| `comments` | 评论数（不是评论内容） |
| `shares` | 转发 / 分享 |
| `reads` | 阅读量 |

`reads` 在两平台都取不到（见 §五），但要**保留这一行**并写 `unsupported`——留着是为了让下游知道「这一项是被查过的，不是漏了」。

### 2.5 边界说明

| 字段 | 类型 | 说明 |
|---|---|---|
| `metrics_verified` | 布尔 | 互动数是否经平台接口校验。**微信一律 `false`** |
| `rights` | 字符串 | 权利说明，如「他人内容，仅参照」 |
| `notes` | 字符串 | 缺口、冲突、待确认 |

## 三、缺失值与精度

互动的每个值必须落在四态之一，**不允许留空**：

| 精度 | 写法 | 含义 |
|---|---|---|
| `exact` | `8` + `exact` | 精确整数 |
| `approx` | `12000` + `approx` | 约数，「1.2万」换算后的**下限** |
| `missing` | 空值 + `missing` | 该条未取到，或页面未显示 |
| `unsupported` | 空值 + `unsupported` | 平台不提供这一项 |

**三条硬规则**：

1. `missing` 与 `unsupported` **不得填数字**；数字不得标 `missing`。
2. **`0` 只有一种含义**：真的是零。看不到就写 `missing`——「没看到」不等于「是零」。这条在实测里踩过：微信底部栏不显示数字时，页面脚本会兜底渲染成 `0`，直接取渲染值会得到假零。
3. `approx` 的值只能当**下限**比较，不得参与均值、比率等精确计算。

### 三之一 展示兜底：显示为 0，判定仍是 missing

契约本身**不兜底**——`missing` 就是空着。但展示与导出需要能直接参与运算的数字，否则前端画图、下游求和、表格渲染都得先判 `null`。

两件事分开做，**不会互相污染**：

| 层 | 取什么 | 缺失时 |
|---|---|---|
| 判定（`check_viral.py`） | 原始 `value` + `precision` | 记 missing，CES 走下限，不够阈值只能判 `undecided` |
| 展示 / 导出（`_note.display_fill`） | 另给 `display` 与 `display_filled` | `display = 0`，`display_filled = true` |

导出结构因此长这样：

```json
"likes": {"value": null, "precision": "missing", "display": 0, "display_filled": true}
```

- `display` 是**给画面用的数字**，求和、画图、排序都可以直接用，不会 `TypeError`。
- `display_filled` 是**分辨依据**：`true` 表示这个 0 是兜底来的，不是「真的是 0 赞」。真 0 会带 `false`。
- `value` / `precision` 原样保留，判定与审计只认这一份。

**`display` 不得回流到判定。** 拿兜底的 0 去算 CES，一条什么也没取到的笔记会得到 `CES = 0`、四项「齐全」，直接判 `not_viral` 并关掉拆解闸门——把「看不到」说成「不火」。这是 `viral-detection.md` §九 明令禁止的错，比不判更糟。

终端输出同样守这条线：缺失项显示 `0（未取到，按 0）`，而不是光秃秃一个 `0`，避免读数的人当场误判。

## 三之二、清洗规则

原始数据里带不可见字符和残留标记，**归一化时必须清掉**，否则比对和统计会静默出错。

| 问题 | 来源 | 处理 |
|---|---|---|
| **零宽字符** `U+200B` `U+200C` `U+200D` `U+FEFF` | 微信 `desc` 的话题标签后常带一串 `\u200b`；实测一条含 9 个 | 删除，不做替换 |
| HTML 实体残留 | `desc` 是两层编码（`\x26lt;` → `&lt;` → `<`） | 先解 `\x26`，再 `html.unescape`，再去标签 |
| `\x0a` 字面量 | `desc` 用 `\x0a` 表示换行 | 转成真实换行 |
| 连续空行 | 去标签后常留空行 | 压成单个换行 |
| 首尾空白 | — | `strip` |
| `@提及` | 正文末尾常有 `@某账号` | 从 `body` 移除，不并入 `tags` |
| 话题符号 `#` | `tags` 字段要求不带 `#` | 去掉 |

**`body` 不含 `tags`。** 标签单独进 `tags` 字段，正文里要剔除——两者重复会让字数统计偏大。实测同一条：含标签 219 字，剔除后 180 字。

`scripts/check_note_record.py` 会拦零宽字符与残留 `\x0a`。

## 四、来源标注

每个互动值标 `source`：

| source | 含义 | 可信度 |
|---|---|---|
| `api` | 第三方接口返回的结构化字段 | 高，原件可复核 |
| `page` | 页面 HTML 内嵌数据 | 高，原件可复核 |
| `shot` | 用户提供截图，人工或视觉读图 | **仅参考**，无法校验真伪 |
| `user` | 用户口头提供 | **仅参考** |

`source = shot` 或 `user` 时，`metrics_verified` 必须为 `false`，且下游**不得据此判断热度或排序**。

## 五、平台差异映射

同一字段在两平台的取法与可得性：

| 字段 | 小红书 | 微信 |
|---|---|---|
| `title` | 接口 `workTitle` | 页面 `title` |
| `body` | 接口 `workDesc` | 页面 `desc`，**需两层解码**（`\x26` → `&`，再 HTML 实体），去标签 |
| `tags` | 从 `workDesc` 抽 `#话题`；页面通道用 `tagList[].name`（正文里是 `#话题[话题]#`） | 从 `desc` 抽 `#话题`，先去零宽字符 |
| `author` | `accountNickname`；页面通道 `user.nickName`（大写 N） | `nick_name` |
| `published_at` | `workPublishTime`；页面通道 `time`（**毫秒**） | `create_timestamp`（秒级）＋ `create_time` 互校 |
| `service_type` | 不适用，留空 | `new_service_type` |
| **媒体** | 接口**只有封面 1 张**（`coverUrl`）；页面通道有全部内页（`imageList`，默认不启用，见 `xhs-capture.md` §二之二） | **全部内页**（`picture_page_info_list`，上限 20） |
| `likes` | `workLikedCount`（api）／`likedCount`（page，可能是 `24.8K`） | 截图（shot） |
| `collects` | `workCollectedCount`（api）／`collectedCount`（page） | 截图（shot） |
| `comments` | `workCommentsCount`（api）／`commentCount`（page） | 截图（shot） |
| `shares` | `workSharedCount`（api）／`shareCount`（page，可能是 `2,044`） | 截图（shot） |
| `reads` | **unsupported** | **unsupported** |

**必须承认的不对称**：

- **小红书接口拿得到互动数、拿不到内页图**；**微信拿得到内页图、拿不到接口互动数**。
- 因此 `media_count` 在小红书接口通道为 `1`（只有封面），在微信侧为实际页数。
- 小红书**页面通道**能补上内页图，但要付出两样代价：`metrics_verified = false`（互动数变约数）、以及合规上的判断（`xhs-capture.md` §七）。
- 这个不对称**不会被契约抹平**。契约统一的是「叫什么、怎么标」，不是「一定都有」。同一个平台的两条通道之间也不抹平——`collector` 不同，`media_count` 与 `metrics_verified` 的合法取值就不同。

## 六、归一化检查清单

每条记录落盘前逐项过，对应 `scripts/check_note_record.py` 的检查项：

1. `platform`、`capture_status`、`collector` 取值在白名单内
2. `collector` 与 `platform` 匹配（`wechat_*` 不能配 `xiaohongshu`）
3. `media_count` 等于媒体表行数，`seq` 连续无跳号
4. 每个媒体行有 `url`；下载失败的写 `note = 下载失败`，不删行
5. 互动表五行齐全（含 `reads`），每行有合法的精度与来源
6. `missing` / `unsupported` 的行值为空；有值的行精度不是 `missing`
7. `platform = wechat` 时，互动 `source` 只能是 `shot` / `user`，`metrics_verified` 必须 `false`
8. `platform = xiaohongshu` 时，`media_count > 1` 只在 `collector = xhs_page` 或 `xhs_cdp` 下成立（页面类通道）；`collector = xhs_api` 却大于 1 要报错——接口确实没有 `imageList`
9. `published_at` 与 `captured_at` 都填了时，前者不应晚于后者
10. `capture_status = failed` 时，`title` / `media_count` 应为空
11. 页面通道（`xhs_page` / `xhs_cdp` / `wechat_page`）且 `media_count > 1` 时：`authorized_by` 必须是 `user_link`；`notes` 必须写明来源通道；`notes` 不得把数据说成「公开」；不该有 `keyword`
12. `collector = wechat_shot` 时，`media_count` 不得大于 1——只有截图，看不到第 2 页

## 七、不做什么

| 不做 | 原因 |
|---|---|
| 用契约字段表达「是不是爆款」 | 判据在 `viral-detection.md`，结论写在 `note-analysis.md`；契约只放事实，混进判断会让「下游只读契约」变成「下游继承结论」 |
| 把两平台的同一指标直接比大小 | 取数方式和精度都不同，小红书是接口精确值，微信是截图读数 |
| 在契约里加平台专属字段 | 会破坏「下游只读契约」的前提；平台细节留在各自采集文件 |
| 让分析层回读原始页面 | 分析层的输入只有契约；缺字段就如实标缺口 |
| 把 `unsupported` 当 0 | 会被当作「零互动」参与计算 |
