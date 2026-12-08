# 已知缺陷

- 记录日期：2026-12-07
- 来源：B1（L0/L1 单测）4 条 + B2（旧 10 条问题回测）5 条（D-10 即旧问题 5）+ 修复过程中连带发现 1 条（D-09）+ 实例测试 2 条（D-11、D-12）
- 状态：**12 条全部已修**（见 `CHANGELOG.md` 未发布段），当前 `pytest` 零 xfail。
- 这份文件的性质因此变了：不再是「待办清单」，而是**防回退手册**。
  每条记一句「别改回去什么」——比记「原来错在哪」更有用，因为下一个改这段代码的人
  不会重犯一模一样的错，但很可能顺手把当初的取舍改回去。
- 为什么曾经用 xfail：注释不会被执行，改坏了没人知道；`xfail(strict=True)` 会在每次
  `pytest` 里提醒「这里还有个该修的东西」，修好后变 XPASS 报错，逼人回来删标记。
  现在标的全删了，**以后再发现缺陷请继续用这个办法**，不要写成注释。

## 已修（12 条，2026-12-07）

| 编号 | 缺陷 | 修法 | 守着的测试 |
|---|---|---|---|
| D-01 | `parse_num` 解析不了「10万+」 | 判单位前先剥末尾 `+`／`＋`，剥空则返回 None | `test_parse_num_trailing_plus`（5 例）、`test_parse_num_rejects_plus_without_number`（6 例）、`test_parse_num_plus_does_not_change_value` |
| D-02 | `promise_match` 低估同义改写 | 改比 `solid_chars`（实词单字集）而非二字片段 | `test_synonym_rewording_not_fail`（16 对真实归纳样本）、`test_synonym_rewording_is_symmetric` |
| D-03 | 0.6 单点阈值无缓冲 | 改三档：`PROMISE_WEAK=0.5` / `PROMISE_FAIL=0.25` | `test_judge_promise_boundaries`（9 个边界值）、`test_threshold_has_buffer` |
| D-04 | `check_wechat_ref.read_kv` 不剥注释 | 加 `re.sub(r"<!--.*?-->", "", ...)`，与其余 5 份对齐 | `test_wechat_ref_read_kv_strips_comment`、`test_wechat_ref_read_kv_keeps_url_fragment` |
| D-05 | `palette resolve` 部分命中返回 1 | 退出码改按「有无可用结果」判：部分命中 0 | `test_palette_partial_hit_exits_zero`、`test_palette_all_miss_exits_one` |
| D-06 | `adopt` 不接受生图工具默认命名 | 新增 `import-image` 子命令改名归位；`adopt` 报错列出目录实际图片 | `test_import_image_*`（6 例）、`test_adopt_error_lists_existing_images` |
| D-07 | `new`/`adopt` 不写 `pages_total`，gate 锁死 | `new --pages N` + `adopt` 按 plan.md 页块数补写 | `test_new_records_page_total_when_given`、`test_adopt_infers_page_total_from_plan`、`test_adopt_does_not_overwrite_page_total` |
| D-08 | `gate` 缺页数不给补写命令 | 报错行带可照抄的 `workspace.py state` 命令 | `test_gate_hints_missing_page_total` |
| D-09 | `check_note_record` 在非纯数字值上崩 traceback（D-01 连带发现） | 算 `approx-suspicious` 前先 `value.isdigit()`；`bad-value` 报错补换算示例 | `test_note_record_does_not_crash_on_raw_display_value`、`test_note_record_accepts_normalized_approx` |
| D-10 | 未用「」标注的图上文字整条绕过合规检查（旧问题 5） | 未标注原文进 `located` 照查违规词；`text-unmarked` info→warning；`level_of` 无「」时按冒号切；`plan-empty` 判空连 `unmarked` 一起看 | `test_unmarked_*`（4 例）、`test_unmarked_spec_line_does_not_bypass_absolute_check`、`test_marked_spec_line_behaves_identically`、`test_plan_empty_*`（2 例） |
| D-11 | 双源比对把排版差异判成提取出错（7 页报 6 个 error） | 三档判定：逐条相等→不报；字符流相等→`text-layout` info；spec 多出的是来源条／页码→`text-supplement` info；其余→error 并点名方向 | `test_*_is_info_not_error`（3 例）、`test_compare_tolerates_supplement_and_linebreak`、`test_compare_still_blocks_real_missing_sentence` |
| D-12 | 嵌套引号被非贪婪正则截断（丢字） | `extract_quotes` 按配对深度切分，内层引号原样保留；漏闭合也收进来 | `test_extract_quotes`（7 例）、`test_extract_quotes_keeps_unbalanced_quote_in_text` |

已修的详细记录见 `CHANGELOG.md` 的「未发布」段。正文只留「别改回去」的提醒。

---

# 已修缺陷的回退提醒

下面每条的正文压成了「修了什么 + 别改回去什么」。
现象与根因的完整记录见 `CHANGELOG.md` 的「未发布」段。

## D-02　`promise_match` 低估同义改写（已修）

**改了什么**：`promise_match` 比 `solid_chars`（实词单字集），不再比 `solid_grams`（二字片段）。

理由：二字片段要求两个字相邻且顺序一致，而同义改写恰恰把搭配打散。
16 对真实归纳的同义写法，用二字片段**最低 0.143、最高 0.500，无一过线**，
全部被 `promise-mismatch` 拦下；换单字后 14 对直接通过、2 对进 warning，零误拦。

**别改回去的三件事**：

1. **不要为了「更准」把 `solid_chars` 换回 `solid_grams`。** 直觉上二字片段更像词、更准，
   但它衡量的是「这个词有没有原样出现」，不是「说的是不是一件事」。
   换回去会立刻让 6 个测试变红——`test_synonym_rewording_not_fail` 16 对里大部分过不去。
2. **`solid_grams` 不能删。** `promise-orphan` 与 `body-no-bridge` 还在用它，那两处要的
   恰恰是精度（关键词有没有真的出现在正文里），单字撞车太多。**两种粒度服务两种判断。**
3. **误拦比漏提示更糟。** 用户被拦了会去改一句本来没问题的文案，文案质量下降；
   而 warning 只是提示，人还能自己判断。所有「要不要提高门槛」的讨论都从这句出发。

## D-03　阈值从单点 0.6 改三档（已修）

**改了什么**：

| 档位 | 条件 | 处置 |
|---|---|---|
| `ok` | ≥ `PROMISE_WEAK`（0.5） | 通过 |
| `weak` | `PROMISE_FAIL`（0.25）~ 0.5 | warning |
| `fail` | < 0.25 | error |

阈值不是拍的，是 26 对样本标定的：同义改写 0.29~0.75（中位 0.57），跨赛道不同承诺
0.00~0.12。两者之间有 0.17 的空隙，而 0.40~0.60 区间里**8 个样本全是同义改写、
0 个不同承诺**——所以 0.5 这条线不会误拦。

**别改回去的两件事**：

1. **不要退回单点阈值。** 「清掉相册重复照片很简单」曾经恰好 0.600，加一个字就翻转结论。
   `test_threshold_has_buffer` 断言两档间距 ≥0.2，就是防这个。
2. **`weak` 不要升成 error。** 那一档里混着「合法的同义改写」和「同一话题的不同切入点」
   （如「清理相册垃圾文件」vs「清掉相册重复照片」，共享话题词但不共享对象），
   词面分不开。升成 error 会先误拦正样本——同义里最低的两对是 0.29、0.44。

**已知局限，不要假装不存在**：`test_shared_topic_only_reaches_weak` 显式记录了这一档
只到 warning。真要收紧，得判断「对象词是否一致」，需要句法信息，超出词面方法的范围。

## D-01　`parse_num` 解析不了「10万+」

**原现象**

```python
parse_num("10万+")   # 修复前 -> None，应为 100000.0
parse_num("3.5万+")  # 修复前 -> None，应为 35000.0
parse_num("10万")    # -> 100000.0  ← 没有加号时一直是对的
```

**根因**

`parse_num` 判断单位只看字符串**末尾**是不是 `万/W/k`。`"10万+"` 的末尾是 `+`，
两个分支都不命中，落到纯数字正则上遇 `万` 失败，返回 `None`。

`t1_reads()` 第一行是 `if not is_numeric(reads): return None`，`is_numeric` 依赖
`parse_num`。所以 `reads` 带加号会让 **T1 整条通道跳过**，退到 T2 的 CES——
而微信的 CES 多数只是下限，结论从「确认是爆款」降级为「不可判定」。
**微信侧最该判为爆款的那批样本，恰好判不出来。**

**修法（2026-12-07）**

判单位之前先剥末尾的 `+`／`＋`（全角也要收，中文输入法下很容易打出来）：

```python
s = (raw or "").strip().replace(",", "").replace("，", "")
s = s.rstrip("+＋").strip()          # ← 新增这一行
if not s:
    return None                      # 剥空了要拦住，别让 float("") 抛异常
```

**别改回三件事**：

1. **不能只在「万」分支前面加一行**。`+` 跟的不一定是万，`1.2w+`、`24.8K+` 一样会出现，
   `test_parse_num_trailing_plus` 里这两个用例就是专门防这种改法的。
2. **剥完必须判空**。`"+"` 剥成 `""`，不拦就会 `float("")` 抛异常，调用方没防就崩——
   校验器崩掉比返回错误值更糟。`test_parse_num_rejects_plus_without_number` 守着。
3. **下限语义不在这个函数里表达**。`10万+` 与 `10万` 都返回 100000，`+` 只说明「十万及以上」，
   这件事由记录字段 `precision = approx` 承担，`t1_reads` 据此在结论里补
   「该刻度是下限，实际可能更高」。想在这里区分下限，得先想清楚 `is_numeric` 与 CES 求和怎么跟着改。

---

## D-09　`check_note_record` 在非纯数字值上崩 traceback（已修，D-01 连带发现）

修完 D-01 做端到端验证时撞出来的：拿一份 `reads = 10万+` 的记录跑 `check_note_record.py`，
不是给出那句已经写好的 `bad-value` 错误，而是直接抛：

```
ValueError: invalid literal for int() with base 10: '10万+'
```

**根因**：`bad-value` 报错之后没有 `continue`，后面算 `approx-suspicious` 时又无条件
`int(value)`。**报了错不等于可以拿它继续算。**

```python
# 改前：value 是「10万+」时 int() 抛异常
if prec == "approx" and value and int(value) < 10000:
# 改后
if prec == "approx" and value.isdigit() and int(value) < 10000:
```

同时把 `bad-value` 的文案补成可照抄的：说清「10万+ / 1.2万 / 24.8K 要按下限换算成
100000 / 12000 / 24800，原始写法记到 notes」。契约（`note-contract.md` §三）要求
`approx` 填换算后的整数，`10万+` 属于违规——**但违规的输入更该得到一句能照着改的话，
而不是一份 traceback。**

**注意**：`value.isdigit()` 不能换成 `value.replace(...)` 之类的前置清洗。
契约规定值字段只放归一化整数，宽容到 `int()` 能算就等于默许了两种写法并存，
下游求和又得各自兼容一遍。

---

## D-04　`check_wechat_ref.read_kv` 不剥行尾 HTML 注释（已修）

六份 `read_kv` 里唯一漏做这一步的。同一行 `- url: https://example.com/a <!-- 来源链接 -->`，
其余 5 份回 `https://example.com/a`，它回整串带注释的值。

```python
# 修法（1 行）
kv[m.group(1)] = re.sub(r"<!--.*?-->", "", m.group(2)).strip()
```

**别改回两件事**：

- 只剥 `<!-- -->`，**不要按 `#` 切**——URL 里的 `#fragment` 是值的一部分，
  `test_wechat_ref_read_kv_keeps_url_fragment` 守着。
- 这条坑是潜伏的：`templates/wechat-ref.md` 现在没有行尾注释，看不出错。
  模板的习惯写法就是「值 + `<!-- 说明 -->`」，用户补一句说明就会让 `url` 比对失败，
  而报出的错与注释毫无关系，从错误信息倒推找不到原因。

---

## D-05、D-07、D-08

这三条来自 2026-11-30 的《问题清单与建议》，跨了 6 个版本（v0.5.0 → v0.11.0）无人复核，
B2 逐条跑命令实测时都存在。原来的现象、根因与修法见 `CHANGELOG.md` 的「未发布」段，
这里只留一句提醒：

- **D-05** 退出码放宽到「部分命中为 0」后，全未命中仍是 1。`test_palette_all_miss_exits_one`
  专门守着这一档——只验「该返回 0」会把退出码改成恒 0，那 `a && b` 里真失败也不断了。
- **D-07** 自动补写页数取 `plan.md` 页块数，不取 `pages/` 目录数。目录一边做一边建，
  按目录数算会把「少做 3 页」当成「已经齐了」。`test_adopt_does_not_overwrite_page_total`
  守着另一半：已登记的值不许被覆盖。
- **D-08** 报错文本现在带可照抄命令。改这段文案时注意 `test_gate_hints_missing_page_total`
  断言的是「有 `workspace.py state`」，不是某个固定句式。

---

## D-06　`adopt` 不接受生图工具的默认命名（已修，旧问题 2）

`adopt` 硬编码查找 `pages/PNN/vN.png`，而生图工具默认产出「提示词前缀＋时间戳」的长中文名，
还常落在别的目录。结果是**图明明生成了，脚本说没有**——新手最容易卡死的一步。

修法两件，不是二选一：

1. 新增 `workspace.py import-image <项目> <页> <源图路径> [--version vN] [--force]`：
   改名归位，非 PNG 自动转 PNG，尺寸不是 3:4 直接给裁切命令。
   **只改名不标记采用**——质检方式得在 `adopt --qa` 单独声明。
2. `adopt` 找不到图时列出 `pages/PNN/` 下实际有哪些图片，并给出 `import-image` 的调用命令。

**别改回一件事**：`import-image` 与 `adopt` 必须分开。合并的话「导入」就隐含「采用」，
质检方式 `--qa` 会在用户没表态时被默认掉，`status --strict` 的未质检告警就失去意义。

---

## D-10　未用「」标注的图上文字整条绕过合规检查（已修，旧问题 5）

`## 上图文字` 里一行没写「」，进 `unmarked`，只报一句 info「未用「」标注，无法检查」
就放过去了。实测 `- 底部小字：这是全网最好的收纳方法` 在 `--commercial` 下 `errors=0`——
**一条绝对化用语完整绕过。**

修法：未标注行的原文进 `located`（合规词检查的数据源），命中时定位到「某层级（未标注）」；
`text-unmarked` 从 info 升 warning。

**别改回两件事**：

1. **别把未标注行整条跳过**。「没标注」只影响字数和两来源比对，不影响「这一行里有没有
   违规词」——找词不需要引号，原文就在那里。**能查的必须照查，查不了的才说查不了。**
2. **别只判 `lines` 来判空**。`plan-empty` 必须连 `unmarked` 一起看，否则同一页会既报
   「上图文字是空的」又说「有一行没标「」」，而用户明明写了字，两条自相矛盾。

另：`level_of` 在无「」时按第一个冒号切（`- 底部小字：内容` → 「底部小字」）。
早期用整行当层级名，提示读成「的「底部小字：这是……」未用「」标注」，层级和原文重复一遍。

---

## D-11　双源比对把排版差异判成提取出错（已修，实例测试发现）

判据是「逐条相等」，不等就报 error。实测 7 页报 6 个 error，核对下来只有 3 页是真差异：
其余是 spec 补了来源条与页码（图上本来就该有这一行）、一句话被断成两行、`01 丁俊晖` 被拆成两条。

**排版习惯不同是常态**：`plan.md` 爱用紧凑写法（一行多个「」用 `／` 隔开），
`spec.md` 一条一行。同一套规则在不同写法下表现完全相反——另外 6 个项目 0 误报，
不是因为规则对，是因为它们两边写法一致。

**别改回三件事**：

1. **别退回「逐条相等否则 error」**。去掉空白标点后比字符流，断行与拆分就抹平了。
2. **别把来源条白名单加宽**。变异测试往 `SUPPLEMENT_RE` 加一个「的」，两条真差异
   立刻被降级成 info。**为了少报 error 去加宽白名单，等于把真问题一起放过。**
3. **别只报「不一致」而不点名**。要区分「spec 多出」与「spec 漏抄」——前者谁错不一定，
   后者基本可以确定是规格单的错，处置完全不同。

---

## D-12　嵌套引号被非贪婪正则截断（已修，实例测试发现）

`「职业生涯第六座「三大赛」冠军」` 用 `re.findall(r"「(.*?)」")` 取出来是
`职业生涯第六座「三大赛`，**丢了 `」冠军` 三个字**。字数少算，照这个清单出图会真的少字。

**别改回 `re.findall(r"「(.*?)」")`**。按配对深度切分，内层引号当普通字符留着
（它在图上就是要显示成引号）。漏写闭合引号的也收进来——丢进 `unmarked` 会报
「这一行没标「」」，而用户明明标了，提示自相矛盾。

---

## 附：B1 顺带澄清的两件事（不是缺陷）

1. **「6 份 read_kv 有 2 份不剥注释」这个说法不准确。** 实测只有 1 份（`check_wechat_ref`）。
   `check_note_analysis.read_kv` 通过 `strip_md()` 剥了注释，`strip_md` 里就有
   `re.sub(r"<!--.*?-->", "", s)`。

2. **键名字符集不同是设计，不是缺陷。**
   - `wechat-ref` / `note-record` 只认 ASCII 键（模板用 `url:`、`likes:`）
   - `note-analysis` / `note-brief` 认中文键（模板用 `页数:`、`角色:`）
   - `promise` 认中文键 **且** 认全角冒号（`- 主承诺：`）

   已在 `tests/test_readers.py` 里逐份声明预期，将来谁改了正则会对不上。
