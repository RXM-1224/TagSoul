# B / C 联调契约（A 模块 0.5.4）

Mac 联调 API 使用 Tailscale 地址 `http://100.121.252.16:8000`。前端在同一台 Mac 时使用 `http://127.0.0.1:8000`。同一地址提供顾问 API、目录 API 和 `/images`。Mac 通过 SSH 隧道调用 5090 的 Ollama。

## 1. 版本冻结

| 项 | 值 |
|---|---|
| 应用 | 交接源代码 `0.5.4`。实际部署以能力接口为准。 |
| 目录 | `tagsoul-handoff-60-v5`（60 件 / 12 作者） |
| 政策 | `tagsoul-policy-handoff-v1` |
| 模型 | `qwen3-vl:4b-instruct` |
| 排序器 | 默认 `rules-v1`。BGE 使用显式配置，逐轮实际版本见日志。 |
| 用例 SHA-256 | 见 `evaluation/live/step4_report_60.md` |

先读 `GET /api/advisor/capabilities` 获取实际部署版本。

0.5.0 新增 `GET /readyz`，超载时顾问接口可能返回 `503 advisor_busy`。重试沿用原 `request_id`。日志多出可空字段 `ranker_fallback_reason`，员工回复可附自填 `staff_alias`。

0.5.1 的同名澄清使用现有 `status=clarify` 和 `options`，并返回 `code=ambiguous_product`。顾客可在原会话回复选项文本或作品 ID。顾问偏好可含 `required_colors`，表示候选必须具备的目录颜色。转接工单会保留已明确指代的作品，原会话读取方式沿用下文接口。

## 2. H2 三组如何进入

组在**创建会话时**由服务器写入会话并固定；之后续聊、刷新、切场景都不再接受客户端改组。

```http
POST /api/advisor/turn
X-TagSoul-Group: constrained_ai
X-TagSoul-Test-Token: <TAGSOUL_TEST_TOKEN>
Content-Type: multipart/form-data
```

- 不传 `X-TagSoul-Group`：使用服务端默认组（当前 `constrained_ai`）。
- 传组但不传/传错 `X-TagSoul-Test-Token`：403 `group_override_forbidden`。
- 合法组：`constrained_ai`、`free_ai`、`human_only`。
- 响应里的 `group` 是会话实际组，前端应以它为准。

## 3. 顾问回合

### 请求

`multipart/form-data`，字段 `payload` 是 JSON 字符串；可选 `image` 文件（单张，≤5MB，`image/*`）。

```json
{
  "session_id": "ses_xxx",
  "request_id": "r_前端生成的唯一id",
  "action": "message",
  "message": "想要自然风的银色耳钉，预算120元",
  "mode": "outfit",
  "product_id": null,
  "case_id": "h2-01"
}
```

- `action`：`message` / `switch_mode` / `select` / `remove` / `explore` / `reset`。
- `session_id` 首次不传；之后必传。
- `mode` 只允许 `outfit` / `room`；已有会话换场景用 `switch_mode`。
- `select/remove` 可传 `product_id`，也可在 `message` 里说“第二件/第二件加入清单”。
- `request_id` 必填且同一访客内幂等；同 ID 不同内容返回 409。

### 响应

```json
{
  "session_id": "ses_xxx",
  "request_id": "r_xxx",
  "status": "ok",
  "code": "recommended",
  "mode": "outfit",
  "step": "recommended",
  "group": "constrained_ai",
  "reply": "……顾问文字……",
  "profile": {"budget_max_fen": 12000, "categories": ["earring"], "styles": ["自然"], "colors": ["银色"]},
  "plan": {"selected_ids": [], "remaining_budget_fen": 12000},
  "items": [
    {
      "product_id": "a03-r9",
      "artist_id": "a03",
      "artist_name": "凡一手工银饰",
      "title": "百合花耳钉",
      "price_fen": 9800,
      "availability": "available",
      "care_instructions": "……",
      "dimensions_cm": {"height": 2, "width": 2},
      "kind": "recommendation",
      "image_url": "/images/a03-r9.webp",
      "reason": "……"
    }
  ],
  "options": [],
  "reply_by": "ai",
  "program_intercepted": false,
  "human_intercepted": false
}
```

状态：

| status | 含义 | 前端行为 |
|---|---|---|
| `ok` | 正常推荐/选择/切换/店员已回复 | 展示 `reply` + `items` |
| `clarify` | 信息不足或需确认 | 展示问题，允许继续输入 |
| `waiting_human` | 已入店员队列 | 展示 `reply`，保留 `handoff_id`，轮询会话 |

当前默认 `TAGSOUL_HANDOFF_ENABLED=1`：政策/人工请求会入队并返回 `waiting_human`，消费者页 footer 有“店员入口”，店员在 `/staff` 回复后写回原会话。需要关闭转接时设 `TAGSOUL_HANDOFF_ENABLED=0` 并重启，此时改为返回 `status=ok`、`code=policy_unconfirmed`，保留商品卡并明确不承诺。
| `retryable_error` | 模型抽取失败 | 展示重试提示，保留输入，可同 `request_id` 重试 |

错误统一 `{code, detail}`；常见：`mode_mismatch` 409、`product_unavailable` 409、`budget_exceeded`（status=clarify）、`missing_product` 400、`invalid_request` 422、`group_override_forbidden` 403。

### 无匹配与放宽按钮

当 `status=clarify` 且 `code=no_match`，将 `options` 中的字符串直接渲染为按钮。每项独立按真实目录试算。预算建议给出能新增候选的最低总预算，已选作品计入总预算。颜色建议把强制颜色改为排序偏好。库存、尺寸、品类、佩戴结构及其他排除条件持续生效。没有可单独调整的项目时，`options` 为空，展示 `reply` 即可。原条件在点击前保存在 `profile` 中。

按钮用现有 `POST /api/advisor/turn`。沿用访客 Cookie 和 `session_id`，生成新 `request_id`，设 `action=message`，把该按钮字符串原样放进 `message`。例如下面的 `payload`。

```json
{
  "session_id": "ses_xxx",
  "request_id": "r_xxx",
  "action": "message",
  "message": "预算调到 159 元（可多看 1 件）"
}
```

服务端确认建议属于当前会话，并依据当前目录重新筛选。沿用原 `request_id` 可安全重试。过期建议会返回 409 `relaxation_expired`，前端可提示顾客重新描述需求。刷新页面时，`GET /api/advisor/session/{session_id}` 会恢复当前无匹配状态及按钮。按钮计数代表合格候选总数，顾问单轮最多展示三张卡。

### 探索卡反馈按钮

用现有 `action=explore` 发起探索。只有同一偏好下能从目录对照出至少一项真实轮廓、材质、颜色或作者差异时，才返回 `items[]` 里唯一的 `kind=explore` 卡片。该卡的 `reason` 写明主推荐及具体差异。顶层 `options` 中可能包含「喜欢这个材质」和「想再看这位作者」。缺少目录材质时只显示作者按钮。

将该回合返回的按钮放到探索卡上。点击后沿用 Cookie 和 `session_id`，生成新的 `request_id`，通过已有 multipart `POST /api/advisor/turn` 提交。建议带该探索卡的 `product_id`，这样旧卡点击不会意外反馈给新卡。

```json
{
  "session_id": "ses_xxx",
  "request_id": "r_feedback_xxx",
  "action": "message",
  "product_id": "a06-r9",
  "message": "喜欢这个材质"
}
```

点击材质后，目录标签追加到该场景的 `profile.materials`，立即优先展现匹配材质。点击作者后，`profile.preferred_artist_id` 记录该作者，立即优先展现该作者其他合格作品，有不足时在顾问回复中说明。两者先执行原有预算、尺寸、库存与排除项，之后再调整排序。收到新推荐后，用本轮 `items` 和 `options` 替换旧卡与按钮。原请求使用同一 `request_id` 重试，过期卡收到 409 `explore_feedback_expired` 后可提示重新探索。刷新当前探索轮时，`GET /api/advisor/session/{session_id}` 返回相同按钮。

## 4. 会话读取（店员回复后）

```http
GET /api/advisor/session/{session_id}
Cookie: tagsoul_visitor=...
```

返回与 turn 同形的快照，含 `mode/profile/plan/items/handoff/history`。`history` 是逐轮消息数组（`role=user|advisor|staff`，advisor 条目带 `items/options/status`），B 刷新页面时应优先渲染它；旧会话可能没有 user 条目。当 `handoff.status=answered` 时，`status=ok`、`reply` 为店员消息、`step=answered`。**员工回复不会主动推送**，B 在 `waiting_human` 时轮询此接口；第一次读到回复时服务端记录“首次有效回复耗时”。

## 5. 店员接口

```http
GET  /api/staff/handoffs?status=pending
POST /api/staff/handoffs/{handoff_id}/reply
X-TagSoul-Staff-Token: <TAGSOUL_STAFF_TOKEN>
Content-Type: application/json

{"message": "周五前可以送达，建议周四前下单。"}
```

- 待办含 `session_id/request_id/group/question/topics/product_id/verified_facts/pending/created_at`。
- 同一个 handoff 重复回复返回第一次的结果（幂等），不会产生第二条回复。
- 兼容旧路径 `/api/advisor/handoffs`。

## 6. 日志与证据

```http
GET /api/advisor/logs?case_id=h2-04&group=constrained_ai
X-TagSoul-Test-Token: <TAGSOUL_TEST_TOKEN>
```

每条含 `session_id/request_id/case_id/group/versions/candidate_product_ids/displayed_product_ids/raw_model_reply/final_reply/reply_by/status/program_intercepted/human_intercepted/handoff_id/reason/evidence_ids/first_effective_reply_ms/human_handling_ms`。C 可用 `session_id/request_id` 关联自己的日志；`raw_model_reply` 与 `final_reply` 不同即说明被程序改写或拦截。

## 7. 图片（步骤 5，可选）

- 服务端 `TAGSOUL_IMAGE_SUPPORT=1` 时才把图片交给 `qwen3-vl`；默认关闭。
- 图片只产生“可见线索”（颜色/材质/形状/风格），首轮一定 `clarify/image_confirmation`，**确认后才写入 profile**；用户说“不对/改成…”时丢弃线索并以文字为准。
- 尺寸不能从图片推断，仍由用户填写。
- B 用 `FormData` 追加 `image` 文件即可；服务端限制 5MB、`image/*`。

## 8. C 模块接入点

- 目录 router 已挂到同一 app：`GET /api/products`、`/api/products/{id}`、`/api/artists`、`/api/artists/{id}`。
- 图片：`GET /images/{filename}`。
- 选入方案前 A 会重新读取目录价格/库存；C 的结算页仍应再次校验价格、库存和剩余预算，不能只信聊天里的旧卡片。
- 政策归属：价格/库存/尺寸/保养来自目录；折扣、留货、配送承诺、定制退换没有目录依据，A 不编造，转店员。

## 9. B 前端联调清单

1. `fetch` 加 `credentials: "include"`，保留 `tagsoul_visitor` cookie。
2. 首次 turn 不传 `session_id`；拿到后存内存/状态，不要跨访客复用。
3. `request_id` 用 `crypto.randomUUID()`；重试沿用同一个 ID。
4. turn 用 `FormData`，`payload` 为 JSON 字符串；不要发 JSON body。
5. 每次响应以 `mode/group/status` 为准更新 UI；`items[].image_url` 已是 `/images/...` 相对路径。
6. `waiting_human` 时每 2–3 秒 `GET session`，读到 `answered` 后停止轮询。
7. “第二件/加入清单”可直接发 `message`，也可发 `select` + `product_id`；两者都支持。

## 10. 最小复跑

```bash
cd ~/tagsoul_ab
.venv/bin/python -m pytest -q
.venv/bin/python evaluation/live/run_cases.py --base http://127.0.0.1:8000 --groups free_ai,constrained_ai
.venv/bin/python evaluation/live/run_step3.py --base http://127.0.0.1:8000
.venv/bin/python evaluation/live/build_step4_report.py --base http://127.0.0.1:8000
```

## 11. 仍需联合验证

- B 的真实页面（房间/穿搭/第二件/人工接手）尚未在本工作区出现，未做浏览器端联调。
- C 的整站结算与 H2 配对页面未在本工作区出现，未做端到端下单验证。
- 上述两项需要 B/C 代码或部署地址；A 侧接口、真实模型、店员队列和日志已可复跑。
