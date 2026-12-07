# 小红书采集

小红书和微信的取数方式不同，**各自实现、互不调用**。本文只管小红书怎么取到数据，取到之后按 `note-contract.md` 归一化。

拆解与重组在 `note-analysis.md`，那里不区分平台。

小红书有**三条通道**，能拿到的东西不一样：

| 通道 | 走什么 | 内页图 | 互动数 | 默认 |
|---|---|---|---|---|
| **接口通道**（§二） | 第三方结构化接口，需 key | ❌ 只有封面 | ✅ 精确整数 | 启用 |
| **页面通道**（§二之二） | 笔记页内嵌数据，移动 UA | ✅ 全部内页 | ⚠️ 部分为约数 | **需显式启用** |
| **MediaCrawler**（`mediacrawler-capture.md`） | CDP 复用本机已登录 Chrome | ✅ 全部内页 | ⚠️ 页面上限值 | **需显式调用** |

后两条**数据等价**（都是页面值、都有全部内页图），只差取数方式：页面通道换 UA，MediaCrawler 用真实登录态。分成 `xhs_page` 与 `xhs_cdp` 两档记录，是为了能查清「这条到底怎么来的」。

**两条页面类通道都与项目原则冲突，默认不启用。** 细节见 §二之二 与 §六。

**取数前先核对前置条件**：清单按通道生效，条目与九项字段定义在 `prerequisites.md`，本文不重复。**清单的入口是「用户选了要看同类笔记」**——小红书侧不主动问爆款，选题门在 `workflow.md` §四 ①之二，那里问过一次并得到肯定答复，才走到这里。

| 走哪条 | 场景值 | 要核对 |
|---|---|---|
| 接口通道（只要标题正文） | **不列清单** | 无。`XHS_API_KEY` 配没配，由调用报错直接反映 |
| MediaCrawler（要内页图） | `xhs-cdp` | Q4 本机电脑、Q5 Chrome、Q6 已登录、Q7 远程调试（**勾选后连接时还要点「允许」**）、Q8 `MEDIACRAWLER_HOME` |
| 页面通道（要内页图） | `xhs-cdp` 同口径 | 同上加 9222；**另需用户点名这一条链接** |

**清单不是授权。** 前置条件齐备不等于可以开页面类通道：仍须用户点名这一条（`authorized_by = user_link`），默认关闭的立场不变。

## 一、能拿到什么

一条小红书笔记，结构化接口返回**固定 14 个字段**：

```
accountNickname, accountUserid, coverUrl, workCollectedCount, workCommentsCount,
workDesc, workId, workLikedCount, workPublishTime, workSharedCount, workTitle,
workType, workUpdateTime, workUrl
```

**接口里没有 `imageList`。** 这句话很重要——`queryWorkDetail` 只有 `coverUrl`，拿不到第 2 张及以后的图。

**页面通道有 `imageList`。** 同一篇笔记，页面内嵌数据 `noteData.imageList` 给出每张图的 `url` / `width` / `height`（§二之二）。两条通道的差集就在这一项上。

## 二、取数路径

| 步 | 做什么 | 失败时 |
|---|---|---|
| 1 | 短链（`xhslink.cn` / `xhslink.com`）→ 读 302 的 `Location`，取 `workId` 与 `xsec_token` | 短链失效：请用户重新复制 |
| 2 | 用 `workId` 调详情接口（第三方，需 key） | 未收录：`code 3203`，记 `capture_status = failed` |
| 3 | 封面图 `coverUrl` 直下 | 下载失败：该行 `note = 下载失败`，不删行 |

**短链解析**：只读第一跳即可，不必跟到登录页。

```bash
curl -s -o /dev/null -D - "https://xhslink.cn/o/<code>" | grep -i "^location:"
```

**接口调用**：走 JSON-RPC over SSE，鉴权用请求头 `X-API-Key`，值读自本地 `.env`，**不打印、不落盘**。

## 二之二、页面通道：能拿到全部内页图

> **默认关闭。** 本节记录的是**已验证的事实**，不是推荐做法。开启前先读 §六 与文末「决策」。

实测样本：`https://xhslink.cn/o/kKrg0WGRkc` → noteId `68ad6d65000000001d00d1ab`（2026-12-04 复测）。

### 2.2.1 请求

| 项 | 值 |
|---|---|
| 入口 | 短链 → 302 读 `Location`，取 noteId 与 `xsec_token` |
| 地址 | `https://www.xiaohongshu.com/explore/<noteId>?xsec_token=<token>&xsec_source=pc_share` |
| 方法 | `GET`，`-L` 跟随 302（`/explore/` 会跳 `/discovery/item/`） |
| 请求头 | **只有 UA 起作用**：iPhone Safari |
| 响应 | 本例 200、**91,304 字节** |

四个变量，实测只有一个决定成败：

| 变量 | 结果 | 是否关键 |
|---|---|---|
| **移动 UA** ＋ 真 token | 200、91,304 B、`likedCount` 命中 2 次 | ✅ 成功 |
| 桌面 UA ＋ 真 token | 200、37,611 B、**跳 `/login`**、命中 0 次 | 失败 |
| 移动 UA ＋ **无** token | 200、23,240 B、跳 `/404/sec_*` | 失败 |
| 移动 UA ＋ 假 token | 未测 | 未知 |
| 路径 `/explore/` vs `/discovery/item/` | 无差别（`/explore/` 302 过去） | ❌ 无关 |

**失败全是 200**，和小红书接口通道的 3203 一样——**只看状态码必误判**。判定只认两条：字节量级（9 万级 vs 3.7 万级 vs 2.3 万级）、以及 `noteData` 是否解析得出来。

**两种失败的性质不同**：有 token 落到登录页，是「要求登录」；无 token 落 `/404/sec_*`，是「这条不存在」。不要混为一谈。

```bash
curl -sSL -o xhs-note.html \
  -A "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1" \
  "https://www.xiaohongshu.com/explore/<noteId>?xsec_token=<token>&xsec_source=pc_share"
```

### 2.2.2 数据在哪

页面里有两份内嵌状态，**只有一份能直接用**：

| 位置 | 形态 | 能否 `json.loads` |
|---|---|---|
| `window.__SETUP_SERVER_STATE__.LAUNCHER_SSR_STORE_PAGE_DATA.noteData` | **合法 JSON**（键名双引号） | ✅ 可以 |
| `window.__INITIAL_STATE__` | 近似 JSON，但含 `jsAssetsList:undefined` | ❌ 报错，需把 `:undefined` 换成 `:null` |

**优先用前者。** 它与小红书接口通道的 `work*` 字段是同一批数据，只是换了键名。

### 2.2.3 字段位置

| 契约字段 | 页面里的写法 | 本例实测值 |
|---|---|---|
| `note_id` | `noteId` | `68ad6d65000000001d00d1ab` |
| `title` | `title` | `退了三次货，终于找到不塌的收纳盒！` |
| `body` | `desc` | 231 字，含 12 个话题标签 |
| `author` | `user.nickName` | `哇咔咔✨` |
| `published_at` | `time`（**毫秒**） | `1756196198000` ＝ `2025-08-26 16:16:38` |
| （别用） | `lastUpdateTime` | `1790583809000` ＝ 2026-09-28，是**改过的时间** |
| `tags` | `tagList[].name` | 12 个，见 §2.2.5 |
| `type` | `type` | `normal`（`video` 为视频笔记） |
| 媒体 | `imageList[].url` / `width` / `height` | 5 张，见 §2.2.6 |

**三个容易踩的键名细节**：

1. **`nickName` 是大写 N**。写 `user.nickname` 取到的是 `None`，不报错、不告警——静默丢作者名。
2. **`time` 是毫秒**（13 位）。当秒用会算出 1970 年。
3. **`cover` 只有 `fileId`，没有 URL**。封面 URL 只能从 `imageList[0]` 取。

**互校通过**：`noteId` 前 8 位是 `68ad6d65`，`int(…,16)` ＝ `2025-08-26 16:16:37`，与 `time` 的 `16:16:38` 差 1 秒。这条规律在页面通道上同样成立，可用来在缺 `time` 时反推。

### 2.2.4 互动数有三种写法

这是与接口通道最大的精度差异，也是本通道最容易写错的地方：

| 原始值 | 数值 | 精度 | 处理 |
|---|---|---|---|
| `"627"` | 627 | `exact` | 直接用 |
| `"2,044"` | 2044 | `exact` | **先去掉千分位逗号** |
| `"24.8K"` | 24800 | `approx` | ×1000，标 `approx` |

同一篇笔记里四种计数写法并不统一：`likedCount: "24.8K"`、`collectedCount: "12.6K"`、`commentCount: "627"`、`shareCount: "2,044"`。

**按值判断，不要按字段判断。** 不能预设「点赞一定是约数」——<1 万时原样返回整数。

`check_note_record.py` 会拦「`exact` 却填了 24800 这类整千数」和「`approx` 却填了 627」。

### 2.2.5 `desc` 的标签写法与微信不同

小红书把标签**写在正文里**，形式是 `#话题[话题]#`：

```
…收纳党冲！#衣物收纳小窍门[话题]# #宝宝衣柜[话题]# #衣柜[话题]# …
```

| 平台 | 标签形态 | 抽取方式 |
|---|---|---|
| 微信 | `#话题` ＋ 尾部零宽字符 | 去 `#`、删零宽 |
| 小红书页面 | `#话题[话题]#` | 去开头 `#`，**并去掉 `[话题]#` 后缀** |

**不去 `[话题]#` 后缀，`tags` 会变成 `衣物收纳小窍门[话题]`**，与 `tagList` 对不上，下游比对静默失效。更稳的做法是**直接用 `tagList[].name`**，不去正文里正则抽——本例 12 个标签，`tagList` 给出的就是干净的 `衣物收纳小窍门`。

正文与标签之间用一个空格分隔；`body` 要剔除标签段，规则见 `note-contract.md` §三之二。

### 2.2.6 图片：声明尺寸是原图，实下 1080 宽

| 项 | 值 |
|---|---|
| `imageList` 条数 | 5 |
| 声明尺寸 | `1921×2560`、`1920×2560`×3、`3024×4032` |
| URL 后缀 | `!h5_1080jpg` |
| **实际下载** | **1080×1439** |
| 下载要求 | 无 Cookie、无 Referer |

**与接口通道的 `coverUrl` 同一个坑**：声明是原图尺寸，实际按 1080 宽等比缩放。比例一致（0.7500～0.7504），像素不同。**判断是否 3:4 请看比例，不要看像素。**

**URL 带时效。** 路径里有 `/202612041049/` 这一段（采集当时的日期时分），推测是签名有效期。**取到就下，不要把 URL 存起来过几小时再下。** 过期时长未验证。

**有声图（livePhoto）。** 本例 `livePhoto: true`，`imageList[i].stream.h264` 里带视频流。按图文采集时不取这一项，也不影响页数统计。

### 2.2.7 取数脚本

字段位置与清洗顺序都已落在 `scripts/fetch_xhs.py`，**文档里不再另存一份代码**——两份会漂移。

```bash
python3 <skill>/scripts/fetch_xhs.py <短链>                      # 只解析 noteId 与 token
python3 <skill>/scripts/fetch_xhs.py <短链> --allow-page-channel  # 才去取页面
python3 <skill>/scripts/fetch_xhs.py <短链> --allow-page-channel --json
```

**页面通道默认关闭，这是有意的。** 不加 `--allow-page-channel` 时，脚本只做短链解析（读 302 拿 noteId 与 `xsec_token`），不请求笔记页，因此拿不到标题、正文与内页图。想走接口通道，就用解析出的 noteId 调 `queryWorkDetail`。

启用页面通道前先确认：记录里 `authorized_by` 要能写成 `user_link`，即**用户点名了这一条链接**。用户只给了关键词不算。

实测（2026-12-04，样本 `68ad6d65000000001d00d1ab`）：5 页、正文 100 字、话题 12 个；`likes 24800`（`approx`）、`shares 2044`（`exact`）——四种计数写法混在一篇里，脚本按值判断精度。

### 2.2.8 取失败长什么样

| 现象 | 判定 |
|---|---|
| 200、9 万字节、`noteData` 解析出 `imageList` | 成功 |
| 200、**3.7 万字节**、落地 URL 含 `/login` | 登录墙：UA 没生效或 token 失效 |
| 200、**2.3 万字节**、落地 URL 含 `/404/sec_` | 笔记不存在或已下架，**换 UA 也没用** |
| 200、无 `__SETUP_SERVER_STATE__` | 判失败，记 `capture_status = failed` |

**判定用 `grab()['pages']` 的长度**：`0` 即失败。失败时按 `failed` 记，**不填标题、不填页数**。

## 三、拿不到什么

下表是**接口通道**的边界。带 ⚠️ 的两项页面通道能补上，见 §二之二。

| 项 | 状态 | 证据 |
|---|---|---|
| 内页图（`imageList`） | ⚠️ **接口拿不到，页面通道有** | 14 个字段里没有；`noteData.imageList` 有 |
| 阅读量 | **平台不公开** | 接口无此字段；第三方接口 `workReadedCount` 恒 `null` |
| 评论内容 | **拿不到** | 只有 `workCommentsCount`（数量），没有正文 |
| 粉丝数 | 详情接口不给 | 仅「低粉爆款榜」接口有 |

**互动数拿到的是精确整数**（`workLikedCount: 0`、`55` 这种裸整数），不是约数——这一点与微信相反，也与**页面通道**相反（页面通道 ≥1 万会缩写成 `24.8K`）。

## 四、归一化映射

采集结果写进 `note-record.md`。字段对应，**按通道分列**：

| 契约字段 | 接口通道 | 页面通道（§二之二） | 精度 / 来源标注 |
|---|---|---|---|
| `platform` | 固定 `xiaohongshu` | 同 | — |
| `note_id` | `workId` | `noteId` | — |
| `url` | `workUrl` | 由 noteId 拼回 | — |
| `collector` | `xhs_api` | `xhs_page` / `xhs_cdp` | — |
| `title` | `workTitle` | `title` | — |
| `body` | `workDesc` | `desc` | — |
| `tags` | 从 `workDesc` 抽 `#话题` | **`tagList[].name`**（别从 `desc` 正则抽，见 §2.2.5） | — |
| `author` | `accountNickname` | `user.nickName`（大写 N） | — |
| `published_at` | `workPublishTime` | `time`，**毫秒** | — |
| `service_type` | 留空（平台无此概念） | 同 | — |
| `media_count` | **1**（只有封面） | **`imageList` 条数** | — |
| 媒体行 | `coverUrl`，宽高按实际下载填 | `imageList[].url`，宽高同 | — |
| `likes` | `workLikedCount` | `likedCount` | `exact` / `approx` ＋ `api` / `page` |
| `collects` | `workCollectedCount` | `collectedCount` | 同上 |
| `comments` | `workCommentsCount` | `commentCount` | 同上 |
| `shares` | `workSharedCount` | `shareCount` | 同上 |
| `reads` | — | — | `unsupported`（平台不公开） |
| `metrics_verified` | `true`（走过接口） | `false` | — |

**`media_count` 的规则按 `collector` 分**：

- `xhs_api`：只能是 **1**——接口确实没有 `imageList`，写大于 1 就是编的。
- `xhs_page`：等于 `imageList` 条数，可以大于 1。此时**图片来自页面通道**，须在 `notes` 里写明「内页图经页面通道获取」。

`check_note_record.py` 按这条分叉校验：`xhs_api` ＋ `media_count > 1` 报错，`xhs_page` ＋ `media_count > 1` 放行并给提示。

**页面通道的互动数一律 `metrics_verified = false`。** 那是页面渲染值，不是接口返回值；`source` 写 `page` 而不是 `api`。数值可能是约数，下游不得据此排序（`note-contract.md` §三 硬规则 3）。

## 五、降级

| 情况 | 处理 |
|---|---|
| 没有 key | 只走短链解析拿 `workId`，记 `collector = xhs_page`、`capture_status = partial`，互动数全部 `missing` |
| 没有 key，但开了页面通道 | 页面通道拿到什么算什么：`collector = xhs_page`，`metrics_verified = false`，`media_count` 照实填 |
| 接口 `3203`（未收录） | `capture_status = failed`，不填标题、不填媒体。**页面通道可能仍有数据**——但要不要用它，见 §六 |
| 笔记被删或受限 | 短链 302 到 `/404/sec_*`，记 `failed` 并保留原始错误码；页面通道同一结果，不必再试 |
| 只能拿到封面 | 正常情况，不算失败；`media_count = 1` |
| 图片 URL 已过期 | 该行 `note = 下载失败（URL 过期）`，不删行；重取页面再下 |

## 六、不做什么

| 不做 | 原因 |
|---|---|
| **默认启用页面通道** | 属规避访问控制；本项目不做平台抓取。§二之二 只记录「什么条件下能拿到」，**是否启用由作者决定**，实现时不得静默打开，也不得在用户没要求时自己换 UA |
| 用 UA 换来的数据当「公开数据」展示 | 它来自需要登录才能正常显示的页面，来源要在记录里标明 |
| 用点赞数反推阅读量 | 无依据；平台算法权重不公开 |
| 把 `3203` 当「笔记不存在」 | 它同时表示「解析失败」和「优质库未收录」，二者不可区分 |
| 为了一条笔记反复重试 | 3203 重试不改变结果，且每次调用都计费 |

## 七、页面通道的决策

这一条**没有替作者拍板**，两边都摆出来。

**支持启用**

- 内页图是拆页的唯一入口。没有 `imageList`，小红书只能拆到「标题 + 正文 + 封面」，`note-analysis.md` 只能走深度 B。
- 纯 HTTP，不改一个 header 就够，不存凭据、不碰账号，工程成本极低。
- 接口返 `3203` 的笔记（含新发布、未收录），页面通道照样拿得到，而且是**同一篇的完整数据**。

**反对启用**

- 它绕过的是登录墙。原文是「未登录不能看」，换 UA 之后能看——性质上属规避访问控制，不因「不改 Cookie」而变轻。
- 不符合本项目「不做平台抓取」原则。这条原则的另外两个理由（职责越界、不可移植）已经弱化，**「合规风险」没弱化**。
- 一旦启用，`metrics_verified = false` 的笔记会变多，下游「以爆款为主再生成」的分量要重新算。

**如果决定启用**，落地要求：

1. 只有用户明确要求「要这篇的内页图」时才走，不默认执行。
2. 记录里 `collector = xhs_page`、`metrics_verified = false`、`notes` 写明来源通道。
3. 不做批量遍历、不做榜单扫描——只针对用户给的那一条链接。
4. 遵守 §六，不把它包装成「平台公开数据」。

**第 2、3、4 条由脚本拦，第 1 条靠 `authorized_by` 字段。**

| 要求 | 谁在管 | 具体检查 |
|---|---|---|
| 1 | `check_note_record.py` | 页面通道 ＋ `media_count > 1` 时，`authorized_by` 必须是 `user_link`；留空报 `missing-authorized-by`，填 `user_search`／`batch_scan` 报 `page-channel-needs-user-link` |
| 2 | `check_note_record.py` | `notes` 缺「页面通道 / 页面获取 / UA / xhs_page」等明确说法即报错 `notes-missing-channel` |
| 3 | `check_note_record.py` | 页面通道却填了 `keyword`，报提醒 `page-has-keyword`（有搜索词说明可能来自批量遍历） |
| 4 | `check_note_record.py` | `notes` 出现「公开 / public」却没写来源通道，报错 `notes-as-public` |

**这四条对微信同口径**（`collector = wechat_page` 时同样生效）。`authorized_by` 的定义见 `note-contract.md` §2.1.1——用户给关键词是授权搜索，不是授权逐条抓页面。

另：`check_note_analysis.py` 会拦「把 `approx` 当精确值引用」（`approx-cited-as-exact`）；本通道的互动数是约数，CES 算出来是**下限**，够阈值可判 `viral`，不够阈值只能 `undecided`（`viral-detection.md` §2.2.1）。
