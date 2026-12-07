# MediaCrawler 采集通道

小红书第三条取数通道，走 [MediaCrawler](https://github.com/NanmiCoder/MediaCrawler) 的 CDP 模式，复用本机已登录的 Chrome。

**它不替代前两条，而是补一个工程位置**：数据跟 `xhs_page` 等价（内页图全、互动数是约数），但不用自己维护 UA、token、签名，反检测也已处理。取舍见 §一。

微信侧不走这条，用 `fetch_wechat.py` —— 那边 MediaCrawler 没有增量，见 §六。

## 零、从装到跑通

这一节只给最短路径，不讲取舍。为什么值得走这条通道见 §一；首次使用要核对哪五项见 §1.1；卡住了见 §五。

**下面这段在你跑 agent 的项目目录里执行**（不是在本仓库、也不是在 MediaCrawler 目录），第 1 步末尾的 `cd -` 会带你回到这里，后面写的 `.env` 才落在正确位置。

```bash
# 1. 装（在本仓库之外，独立虚拟环境，约 480 MB）
#    最后的 cd - 是回到你原来的目录，别省：下一行的 .env 要写在这里
git clone --depth 1 https://github.com/NanmiCoder/MediaCrawler.git "$HOME/MediaCrawler"
cd "$HOME/MediaCrawler" && uv sync && cd -

# 2. 指向它：写进跑 agent 那个目录的 .env（不是 MediaCrawler 目录）
echo "MEDIACRAWLER_HOME=$HOME/MediaCrawler" >> .env

# 3. 先登录。用同一个 Chrome 打开 xiaohongshu.com，确认右上角是头像而不是「登录」
#    登不上时看 §5.3

# 4. 开调试口
#    Chrome 地址栏输入 chrome://inspect/#remote-debugging
#    勾选 Allow remote debugging for this browser instance
#    看到 Server running at: 127.0.0.1:9222

# 5. 先探一下（只读探测，不启动任何进程）
python3 scripts/env_check.py --scenario xhs-cdp

# 6. 采一条。链接必须是用户点名的那一条
python3 scripts/collect_via_mediacrawler.py --type detail --id "<笔记链接>" --out note.json
#    执行后立刻盯屏幕：Chrome 会弹「要允许远程调试吗？」→ 60 秒内点「允许」

# 7. 归一再自检。JSON 不能直接进契约
#    先按 note-contract.md 把 note.json 写成 note-*.md（这一步由 agent 或人做，没有自动转换器）
python3 scripts/check_note_record.py inputs/note-xxx.md
```

第 3 步和第 6 步是最容易卡住的两步，失败点都不明显：**没登录**（退出码 1）、**弹框没点「允许」**（退出码 4）。两者的区别与修法见 §五。

**两个硬前提，改过 MediaCrawler 配置的人要特别注意：**

| 前提 | 应为 | 改错会怎样 |
|---|---|---|
| 存储格式 | `SAVE_DATA_OPTION = "jsonl"`（上游默认） | 改成 `csv` / `db` / `sqlite` 等，脚本找不到产物，报「没有产出 contents 文件」——提示会把人往「登录态失效」上带，真实原因是格式不对 |
| `.venv` 位置 | `<MEDIACRAWLER_HOME>/.venv` | 脚本只认 `.venv/Scripts/python.exe`（Windows）与 `.venv/bin/python`。用 conda 或别的目录名，会报「没有 .venv」 |

产物落在 `<MEDIACRAWLER_HOME>/data/{xhs,wechat}/jsonl/{detail,search}_contents_*.jsonl`，目录名由 `--platform xhs` / `wechat` 决定。脚本取该目录下**修改时间最新**的一个文件，再用记录里的 `last_modify_ts` 只留本次新增的部分——jsonl 是累积追加的，不过滤就会把上次跑的数据一起带出来，看起来像成功。所以出现「共 N 条均为旧数据」时，文件读到了、抓取没有新增，问题在登录态、链接或限流，不在读文件这一步。

上游也支持 `pip install -r requirements.txt`，但**本脚本靠 `.venv` 定位解释器**——装到全局环境会因找不到 `.venv` 直接报错。所以还是用 `uv sync`，别换目录名。

## 一、为什么要单独一档

三条通道拿到的数据并排看：

| | `xhs_api` | `xhs_page` | `xhs_cdp` |
|---|---|---|---|
| 内页图 | ❌ 只封面 | ✅ 全部 | ✅ 全部 |
| 互动数精度 | ✅ 精确整数 | ⚠️ 约数 | ⚠️ 约数（`1.5万`） |
| 前置成本 | 第三方 key | 换 UA | 开 Chrome + 勾远程调试 + **连接时点「允许」** |
| `metrics_verified` | `true` | `false` | `false` |
| 是否绕过登录墙 | 否 | 是 | 是 |

**数据上 `xhs_cdp` 与 `xhs_page` 平级，没有精度优势。** 选它的唯一理由是**稳定性**：URL 签名、`xsec_token` 时效、反爬判断都由 MediaCrawler 处理，不用自己跟。

代价是两样：

1. **请求记在用户账号上。** CDP 用的是真实登录态，所有请求都以这个账号发出。比换 UA 更实在，账号风险从「理论」变成「具体」。
2. **多了两个外部依赖**：MediaCrawler 本体，以及一个开着远程调试的 Chrome。

### 1.1 走这条通道前要核对的五项

清单定义在 `prerequisites.md`，场景值 `xhs-cdp`，条目 Q4–Q8：

| 条件 | 对应条目 | 一句话 |
|---|---|---|
| 本机电脑 | Q4 | 在自己电脑上跑，云端容器没有可复用的登录态 |
| Chrome | Q5 | 标准版即可，136+ 也行 |
| 已登录小红书 | Q6 | **用你自己的账号**；这一项脚本查不了，只能由用户的话支撑 |
| 远程调试 | Q7 | `127.0.0.1:9222` 在监听，**且连接时点过「允许」** |
| `MEDIACRAWLER_HOME` | Q8 | 指向仓库外安装的 MediaCrawler，且已 `uv sync` |

**首次调用这条通道时在对话里逐项过一遍**，结果写进 `state.json` 的 `prerequisites`。**Q6 不得因为 `env_check.py` 没报错就写成已满足**——脚本只能探端口和目录，探不出登录态。

**清单之外要单独说一句：开始取数后守着屏幕。** 第一次连接时 Chrome 会弹「要允许远程调试吗？」，**60 秒内必须点「允许」**（详见 §5.2 第 3 条）。这一句不要塞进 Q7 那一行里——用户是照着清单逐项打勾的，行尾的补充条件会被跳过。

**这五项齐备也不等于授权**：仍须用户点名这一条链接，`authorized_by = user_link`（§八）。

## 二、实测结论（2026-12-04）

样本 `6ac30af6000000001801241b`（13 图）：

| 项 | 实测 |
|---|---|
| `image_list` | 13 张，全部内页 ✅ |
| `liked_count` | `'1.5万'` → 15000，`approx` |
| `collected_count` | `'3825'` → `exact` |
| `comment_count` | `'1533'` → `exact` |
| `share_count` | `'374'` → `exact` |
| 作者 | `昭***柚` —— **脱敏值** |

**三个必须如实转述的限制**：

| 限制 | 表现 | 处理 |
|---|---|---|
| 互动数是约数 | `liked_count` 是字符串 `1.5万`，不是接口整数 | 用 `_note.parse_count` 按值判精度，`metrics_verified` 固定 `false` |
| 作者被脱敏 | MediaCrawler 把昵称换成 `昭***柚`、user_id 换哈希（防骚扰的有意设计） | `author_masked = true`，**不得据此做账号识别或跨笔记聚合** |
| 图片无宽高 | `image_list` 只有 URL，逗号分隔 | `width` / `height` 留空，**不按 3:4 猜** |

第一条是最容易犯的错：看到 `15000` 就当精确值用。项目里 `approx-cited-as-exact` 会拦。

## 三、两条命令

```bash
# 单篇：用户点名了一条链接 → 产出契约记录
python3 scripts/collect_via_mediacrawler.py --type detail --id "<链接>"

# 搜索：只出候选表，供人挑
python3 scripts/collect_via_mediacrawler.py --type search --keywords 低情商
```

MediaCrawler 路径按 `--home` → `MEDIACRAWLER_HOME` 顺序找，找不到报错并提示。`MEDIACRAWLER_HOME` 写在 `.env` 或进程环境变量里都认，**进程环境变量优先**——与本项目其他配置同一条读取路径（`_common.load_env()`），不要为它单独记一套写法。

**先问环境能不能用**：`env_check.py --scenario xhs-cdp` 的 `checks.prerequisites` 会逐项报出 Q4–Q8 哪一项缺（目录、`.venv`、Chrome、CDP 端口、登录态需人工确认），`checks.mediacrawler` 另给这条通道的整体结论。只读探测、不启动进程。阶段 ③ 跑环境检查时就能知道小红书有没有内页图通道，不必等到取数失败才发现。

`MEDIACRAWLER_HOME` 是唯一的路径来源，不扫盘猜——写死路径在别人机器上必然错，扫盘既慢又容易误判。**留空时不是错误，只是这条通道不可用**（小红书仅剩封面图），其余环节照常。

只读它的产物（`adapt_mediacrawler.py`），或通过子进程调它（`collect_via_mediacrawler.py`）。**两者都不 import MediaCrawler 的任何模块**——它有自己的虚拟环境（约 480 MB，playwright + 十几个包），而本项目脚本的原则是「标准库 + requests」。依赖隔离靠进程边界，不靠包管理。

### 3.1 参数

| 参数 | 取值 / 默认 | 说明 |
|---|---|---|
| `--type` | `detail`（默认）/ `search` | detail 出契约记录，search 只出候选表，见 §四 |
| `--id` | 链接或 ID，多条用逗号分隔 | detail 必填。**多条的边界见 §4.2** |
| `--keywords` | 关键词，多条用逗号分隔 | search 必填。微信不支持 search |
| `--platform` | `xiaohongshu`（默认）/ `wechat` | 决定 `data/` 下的目录名与 `collector`。**本技能不推荐对微信用它**，理由见 §六 |
| `--login` | `cookie`（默认）/ `qrcode` | 登录态失效时用 `qrcode` 重扫，二维码在用户自己的 Chrome 里，见 §5.3 |
| `--home` | 路径 | MediaCrawler 目录，优先于 `MEDIACRAWLER_HOME` |
| `--timeout` | 600 秒 | 子进程超时。超时返回退出码 1，见 §5.1 |
| `--skip-cdp-check` | 开关 | 小红书跳过 CDP 端口检查。微信本来就不做这项检查，该开关对微信无作用 |
| `--json` / `--out` | 开关 / 路径 | 输出 JSON 或落盘。不给 `--out` 时只打印摘要，**摘要不是契约记录** |

`--type` 与 `--id` / `--keywords` 是互斥的：一次调用只能采一种。**所以不可能「先搜一遍顺手把结果全采了」**——要采必须另起一次 detail，而那一次的 `--id` 从哪来，就是 §4.2 要回答的问题。

### 3.2 从 JSON 到 `note-record.md`

脚本输出 JSON，**不直接写记录文件**。归一化那一步由调用方按 `note-contract.md` 完成，落盘后跑 `check_note_record.py`。

字段对应，四处要特别留意：

| 契约字段 | 脚本 JSON | 注意 |
|---|---|---|
| `collector` | `collector` | 固定 `xhs_cdp` |
| `author` | `author` | **脱敏值**，原样填，不要试图还原 |
| `media_count` | `page_count` | 等于媒体表行数 |
| 媒体 `width` / `height` | `pages[].width` / `height` | **是 null**，留空即可，不要按 3:4 补 |
| `metrics_verified` | `metrics_verified` | 固定 `false` |
| `authorized_by` | `authorized_by` | detail 模式已写 `user_link` |
| `notes` | `clean_notes` | 至少保留「CDP 通道」与「互动数为页面值」两句 |

`clean_notes` 里的提醒可以直接抄进 `notes`，它们本来就是给人看的。

## 四、detail 与 search 的产出不同，这不是疏漏

| 模式 | 产出 | 能否进契约 |
|---|---|---|
| `--type detail` | 契约记录，`authorized_by = user_link` | ✅ 可以 |
| `--type search` | 候选表：标题、类型、页数、封面、链接 | ❌ **不进契约** |

搜索是批量发现。它的产物如果直接落成记录，就是 `batch_scan`，与 `note-contract.md` §2.1.1 的禁令直接冲突。

所以搜索只输出候选表，由人挑出要用的条目，再逐条走 detail。**发现层不产出契约记录**，这是硬规则，不是流程偏好。

### 4.1 候选表不排序、不判热度

**候选表只给事实：标题、类型（图文／视频）、页数、封面、链接。** 不列互动数、不排序、不给推荐指数。

顺序按上游返回的原样保留。`--type search` 的产物里没有 `likes` 字段，也就无从按赞排序——这是有意的：MediaCrawler 的互动数是页面值（`1.5万` 这类约数），拿它排序就是把约数当精确值用，`check_note_analysis.py` 的 `rank-unverified` 与 `approx-cited-as-exact` 拦的就是这个。

**候选表阶段没有可算的判据，所以不判爆款。** 判定要等挑中并走 detail 采到互动数之后，由 `check_viral.py` 按 CES 算（`viral-detection.md`）。在候选表上判热度等于用标题猜数据。

**「图文优先」仍然保留，但不作为排序**：类型是事实标注，视频条目标出来即可，不因为「图文在前」就默认前面那些更好。

**怎么挑由用户决定，agent 不替他选。** 可以提供的客观信息只有：是不是图文、几页、封面长什么样、标题原文。是否相关、能不能借鉴，要用户自己看——这一步没有任何可自动判定的标准，声称「这条更适合你」就是越界。

**挑中一条就立刻走 detail。** 候选表到 `--type detail` 之间没有别的产物。

### 4.2 多条 `--id` 的边界

`--id "a,b,c"` 是支持的：脚本把它原样传给上游，上游按逗号 `split` 成一个列表（`cmd_arg/arg.py:356`），逐个采。**这在机制上就是「一组链接的批量遍历」**——和 `batch_scan` 走的是同一条代码路径，脚本没有能力分辨这一组是用户点的还是自己拼的。

所以边界不能落在「几条」上，只能落在「谁挑的」上：

| 场景 | 判断 | 理由 |
|---|---|---|
| 用户自己贴了 3 条链接，说「这 3 条都看一下」 | ✅ 允许 | 每条都是用户点名的，`authorized_by = user_link` 属实 |
| 用户说「把刚才那 20 条候选全采了」 | ⚠️ 先确认 | 用户确实说了「全采」，但**要让他知道这是 20 次页面访问、都记在他账号上**，并确认他看过这 20 条 |
| agent 把候选表里的 URL 拼成 `--id`，用户没逐个看过 | ❌ 禁止 | 这是把发现层直接倒进契约层，`authorized_by` 会变成假声明 |
| 从榜单／话题页／别人给的表格里批量取链接 | ❌ 禁止 | 没人点名过其中任何一条 |

**最需要防的是第三行。** 它只差一步：候选表本来就带着 `url` 字段，拼一下就能传给 `--id`，一路绿灯产出「`authorized_by = user_link`」的记录，而实际上用户从没见过这些链接。**候选表的 `url` 不是给人复制粘贴用的，是给用户核对用的。**

三条硬规则：

1. **`--id` 里的每一条，都必须是用户在对话里能对得上的链接。** 对不上就说明是 agent 自己拼的。
2. **不得由 agent 从 `--type search` 的产物直接生成 `--id`。** 用户挑完，由用户把链接贴回来；agent 至多把用户点中的那几条**原样回显**请其确认，不能顺手补全。
3. **多条采集必须拆成多条独立记录。** N 条笔记产出 N 个 `note-*.md`，各自 `note_id`、各自 `authorized_by = user_link`。**不得把多条笔记的图合并成一条记录**——`note_id` 与 `pages[]` 的一一对应一旦破坏，下游拆解和授权追溯全部失效。

**多条时的一次性代价要说清**：一次子进程、一次浏览器会话，但 N 条都会以用户账号发出请求，耗时和限流风险随 N 线性上升。超过 5 条建议拆成几次跑，中断时不必从头来。

**这条规则不可由脚本校验，只能靠流程。** 不要为了「看起来严谨」在代码里加一个假的检查——判据在对话里发生过什么，脚本看不到。

## 五、跑挂了怎么办：退出码、CDP 回退与登录态

### 5.1 先看退出码

脚本把失败分成几个明确出口。**1 和 2 各有多个原因共用**，码本身只说明「哪一类」，具体要看它后面打印的提示。

| 码 | 触发 | 通常原因 | 下一步 |
|---|---|---|---|
| `0` | 成功 | 产物已写出 | 归一成 `note-*.md` 后跑 `check_note_record.py` |
| `1` | 超时 | 超过 `--timeout`（默认 600 秒） | 加大 `--timeout`；扫码登录可能没完成 |
| `1` | 上游非零退出 | MediaCrawler 自己报错 | 看紧跟其后的原始输出尾部 |
| `1` | 没有 `contents` 文件 | 本次没产出 | 登录态失效 / 链接无效 / **`SAVE_DATA_OPTION` 不是 jsonl** |
| `1` | `contents` 文件里没有记录 | 文件在，但一行数据都没有 | 多为存储格式或写入失败，同上 |
| `1` | 产物早于本次调用 | 读到的是上次的文件 | 本次没写出，同上 |
| `1` | 无本次新增记录 | 文件在，但都是旧的 | 抓取失败但进程正常退出 → §5.3 |
| `2` | 找不到 MediaCrawler | `MEDIACRAWLER_HOME` 下没有 `main.py` | 用 `--home` 指路，或改正 `.env` |
| `2` | 没有 `.venv` | 没跑过 `uv sync` | 在该目录跑一次 `uv sync` |
| `2` | 缺 `--id` 或 `--keywords` | 参数不全 | 补参数 |
| `2` | 微信 + `--type search` | 微信没有公开搜索接口 | 改 `--type detail --id <文章链接>` |
| `3` | CDP 端口没监听 | `127.0.0.1:9222` 不通 | 见 §5.2 第 1 条 |
| `4` | CDP 回退 | 连上了又掉，回退到无登录态的新实例 | 见 §5.2，多半是没点「允许」 |

`3` 和 `4` 是这条通道最特有的两个失败，也最容易混：

- **`3` = 门没开**。端口不通，在端口检查阶段就拦住了，一次请求都没发出去。
- **`4` = 门开了但没让人进**。端口通、连接被拒，MediaCrawler 已经跑起来了，随后静默回退到全新浏览器。**回退实例的数据不能当本次结果**。

两者的区别在排查时很关键：拿到 `4` 不要再去查端口，端口是通的。

### 5.2 CDP 回退是个陷阱

MediaCrawler 的 `launch_browser_with_cdp` 在 `except` 里直接调 `launch_browser`，**拉起一个全新的 Playwright 浏览器**，日志只写一行 `falling back to standard mode`。

后果：

- 新实例**没有用户的登录态**，需要重新扫码；
- 本通道「复用真实会话」的授权前提也就不成立了；
- 若 Playwright 驱动未装（版本对不上），直接崩在 `Executable doesn't exist`。

`collect_via_mediacrawler.py` 会检测 `falling back to standard mode` 且无 `Successfully connected to browser` 时**直接判失败**（退出码 4），不会把回退实例的数据当成本次结果。

**排查 CDP 连不上**：

1. `chrome://inspect/#remote-debugging` 里勾选 Allow remote debugging，看到 `Server running at: 127.0.0.1:9222`；
2. 端口通**不等于**能连。Chrome 136+ 不再提供 `/json/version`，访问那个会 404，但调试本身是好的——**不要拿 404 判失败**；
3. **勾选只是第一步，还要在连接时的弹框里点「允许」。** 第一次建立连接时 Chrome 会弹「要允许远程调试吗？」，必须在 **60 秒内点「允许」**。

第 3 条是最容易漏的一步：勾选框和弹框是两件事，勾完不等于已授权。

| 点了 | 结果 |
|---|---|
| **允许** | 本次连接成立，可以取数 |
| 取消 / 超时不点 | 连接失败，MediaCrawler 静默回退到无登录态的新实例（退出码 4） |
| 左边那个「在设置中关闭」 | **反向操作**，把远程调试关掉，之后彻底连不上 |

**点错了怎么办**：点了「取消」就重跑一次，会重新弹框；如果重跑不再弹，把 Allow remote debugging 取消勾选、再重新勾上，然后重跑。点了「在设置中关闭」的，要回到 `chrome://inspect/#remote-debugging` 重新勾选。

**这个框的原文**：「一款外部应用请求**完全控制**此 Chrome 会话，包括访问您保存的数据、Cookie 和网站数据，**以及前往任意网址**。」授权范围是**完全控制会话**，不只是「读几个数字」。给用户提示时要把这句一起说，不能只催他点「允许」——他点的是一个实质性的授权。

**能力不等于许可。** 拿到这个能力之后，本技能仍然只允许做一件事：取用户点名的那一条公开笔记页。**不许读密码或 Cookie**，不许借这个能力访问与本次任务无关的站点，不许在 `notes` 里把结果说成「公开数据」（`check_note_record.py` 有 `notes-as-public` 检查）。

**取数前提醒用户守着屏幕**：这个框只在连接那一刻出现，60 秒不点就消失，得重来一次。

### 5.3 登录态失效了怎么恢复

**先分清一件事：这条通道的登录态来自你那个 Chrome，不是来自 `COOKIES`。**

脚本固定给上游传 `--lt cookie`，而上游 `config/base_config.py` 里 `COOKIES = ""` 是空的。这**不影响**正常取数——CDP 模式下 MediaCrawler 拿到的是你 Chrome 的会话，只有它先调 `pong()` 判断没登录，才会去走登录流程。也就是说：

| 你 Chrome 的状态 | 会发生什么 |
|---|---|
| 小红书还登着 | `pong()` 通过，直接用这个会话取数，`COOKIES` 是空的无所谓 |
| 登录态已失效 | `pong()` 失败 → 走登录流程 → `--lt cookie` 带的是空 cookie → **登录失败** → 本次无产出（退出码 1） |

所以看到「没有产出 contents 文件」时，**先去那个 Chrome 打开 `xiaohongshu.com` 看右上角是不是还显示头像**，不要先去翻 `.env`。

**恢复只需跑一次 `--login qrcode`：**

```bash
python3 scripts/collect_via_mediacrawler.py --type detail --id "<笔记链接>" --login qrcode
```

跑起来之后有两件事要知道：

1. **二维码显示在你自己的 Chrome 里**，不是终端、也不是新弹出来的窗口。CDP 模式下 MediaCrawler 是在你已登录的那个 Chrome 里新开一个标签页打开登录页，回头看你浏览器就行。
2. 扫完登录态就写在这个 Chrome 里了。**之后再跑用默认的 `--login cookie` 即可复用**，不必每次都扫码。

`--login` 只有 `cookie` / `qrcode` 两个取值。上游 `--lt` 还支持 `phone`，本脚本**没有开放**——手机号登录要额外收集手机号和验证码，属于本项目明确不索取的信息（`prerequisites.md` §五）。

注意 `--login` 是本脚本的参数名，传给上游时是 `--lt`。看到 MediaCrawler 日志里出现 `--lt` 不要以为是另一个参数。

**扫码也失败时，按这个顺序排除**：那个 Chrome 是不是被别的进程占着（同一份 profile 只能有一个实例开调试）→ Playwright 驱动是否齐全（`uv run playwright install chromium`）→ 平台是否要求短信验证（这种情况只能用户自己在浏览器里完成，agent 不介入）。

## 六、微信侧不接

`fetch_wechat.py` 已经能取到同样的字段（标题、正文、页数、内页图），而且是纯 `requests`、不需要浏览器。MediaCrawler 的微信实现**没有增量**，多出来的只是一层依赖与一个必须先开的 Chrome。

所以微信仍走原通道，`collector = wechat_page`。若确实通过 MediaCrawler 跑过微信，记录里要在 `notes` 写明「经 MediaCrawler 通道获取」，避免和 `fetch_wechat.py` 的产物混在一起查不清。

## 七、不做什么

| 不做 | 原因 |
|---|---|
| 把搜索结果直接落成契约记录 | 等于 `batch_scan`；发现层与契约层必须分开 |
| 由 agent 把候选表的 `url` 拼进 `--id` | 用户没点名过这些链接，`authorized_by = user_link` 会变成假声明（§4.2） |
| 把多条笔记的图合并成一条记录 | `note_id` 与 `pages[]` 的对应关系断了，拆解与授权追溯都失效 |
| 把 `1.5万` 换算后当精确值 | 约数只能当下限比，不得参与均值、比率 |
| 用脱敏作者名做账号聚合 | `昭***柚` 是防骚扰设计，不指向具体账号 |
| 按 3:4 反推图片宽高 | MediaCrawler 不给尺寸，猜出来的比例会污染下游排版判断 |
| 在 MediaCrawler 里改代码来适配本项目 | 它是上游项目，改动会在升级时丢失；适配只在 `adapt_mediacrawler.py` 做 |
| 把 CDP 回退当作成功 | 回退实例没有用户登录态，数据与授权前提都不成立 |

## 八、与页面通道共用同一套落地要求

`xhs_cdp` 在 `check_note_record.py` 里与 `xhs_page` 同归 `PAGE_COLLECTORS`，四条要求全部适用：

1. 只在用户点名这一条时才走 —— `authorized_by` 必须是 `user_link`
2. `collector` / `metrics_verified` / `notes` 写明通道 —— `notes-missing-channel`
3. 不批量、不扫榜 —— 页面类通道填了 `keyword` 就提醒
4. 不包装成「公开数据」 —— `notes-as-public`

**`xhs_cdp` 不设 `media_count` 门槛。** `xhs_page` / `wechat_page` 只在 `media_count > 1` 时才查这四项——单图可能只是接口给的封面，没走页面。但 `xhs_cdp` 的整条记录（标题、正文、互动数）都来自复用登录态的会话，**哪怕只有 1 张图也同样绕过了登录墙**。所以单图的 `xhs_cdp` 记录照样要 `authorized_by = user_link`。

这条差别是用单图样本跑端到端时发现的：最初四项检查都挂在 `media_count > 1` 上，一条 1 图的 CDP 记录能带着空的 `authorized_by` 直接过校验。

另加两条 `xhs_cdp` 专属：

| 检查 | code | 说明 |
|---|---|---|
| `metrics_verified` 必须 false | `xhs-cdp-verified` | 页面渲染值不是接口值 |
| 互动数来源不能标 `api` | `xhs-cdp-source` | 只能标 `page` |
