# 笔记记录

<!--
平台无关的统一格式。字段定义见 references/note-contract.md，校验用 check_note_record.py。
采集层（xhs / wechat）各自产出，归一化后填这里；下游只读这份文件。
互动每行必须带精度与来源：exact / approx / missing / unsupported。
-->

## 标识

- platform:            <!-- xiaohongshu / wechat -->
- note_id:
- url:
- captured_at:        <!-- YYYY-MM-DD -->
- capture_status:     <!-- ok / partial / failed -->
- collector:          <!-- xhs_page / xhs_cdp / wechat_page / wechat_shot（xhs_api 已停用，不得再用） -->
- keyword:
- authorized_by:      <!-- 页面通道必填 user_link；其余留空。见 note-contract.md §2.1.1 -->

## 内容

- title:
- body:
- tags:
- author:
- published_at:
- service_type:      <!-- 微信填 8 / 1 / 0，小红书留空 -->

## 媒体

- media_count:

| seq | kind | url | width | height | note |
|---|---|---|---|---|---|
| 1 | image | | | | |

## 互动

| metric | value | precision | source |
|---|---|---|---|
| likes |  |  |  |
| collects |  |  |  |
| comments |  |  |  |
| shares |  |  |  |
| reads |  | unsupported |  |

## 边界说明

- metrics_verified:   <!-- 微信一律 false -->
- rights:
- notes:
