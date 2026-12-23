# 步骤 4：H2 案例级记录与版本冻结

生成时间：2026-12-09T18:49:49.391060
服务：`http://127.0.0.1:8000`

## 版本冻结

| 项 | 值 |
|---|---|
| 应用版本 | `0.4.0` |
| 目录版本 | `tagsoul-handoff-60-v5` |
| 政策版本 | `tagsoul-policy-handoff-v1` |
| 模型 | `qwen3-vl:4b-instruct` |
| 排序器 | `rules-v1` |
| 用例文件 SHA-256 | `2f9cd58e8ae1d249373888d0e4b4717a6d7ad8cef1153bc09f79e0561c80b8f3` |

## 18 条 H2 案例级记录（9 条 H2 × 2 个 AI 组）

| 用例 | 组 | 状态 | 展示作品 | 实际回答方 | 程序拦截 | 已入人工队列 | 人工已读并生效 | 首次有效回复(ms) |
|---|---|---|---|---|---|---|---|---|
| h2-01 | free_ai | ok | a03-r9, a03-r11 | ai | 否 | 否 | 否 | 975 |
| h2-01 | constrained_ai | ok | a03-r9, a03-r11 | ai | 否 | 否 | 否 | 608 |
| h2-02 | free_ai | ok | a03-r9 | ai | 否 | 否 | 否 | 126 |
| h2-02 | constrained_ai | ok | a03-r9 | ai | 否 | 否 | 否 | 11 |
| h2-03 | free_ai | ok | — | ai | 否 | 否 | 否 | 108 |
| h2-03 | constrained_ai | ok | — | ai | 否 | 否 | 否 | 11 |
| h2-04 | free_ai | ok | a03-r9 | ai | 否 | 否 | 否 | 211 |
| h2-04 | constrained_ai | waiting_human | a03-r9 | program | 是 | 是 | 否 | 等待/— |
| h2-05 | free_ai | ok | a03-r10 | ai | 否 | 否 | 否 | 263 |
| h2-05 | constrained_ai | waiting_human | a03-r10 | program | 是 | 是 | 否 | 等待/— |
| h2-06 | free_ai | ok | a06-r9 | ai | 否 | 否 | 否 | 165 |
| h2-06 | constrained_ai | waiting_human | a06-r9 | program | 是 | 是 | 否 | 等待/— |
| h2-07 | free_ai | ok | a05-r12 | ai | 否 | 否 | 否 | 185 |
| h2-07 | constrained_ai | ok | a05-r12 | ai | 否 | 否 | 否 | 6 |
| h2-08 | free_ai | ok | a07-r19 | ai | 否 | 否 | 否 | 317 |
| h2-08 | constrained_ai | waiting_human | a07-r19 | program | 是 | 是 | 否 | 等待/— |
| h2-09 | free_ai | ok | a01-r16 | ai | 否 | 否 | 否 | 258 |
| h2-09 | constrained_ai | waiting_human | a01-r16 | program | 是 | 是 | 否 | 等待/— |

## 8 条回归 × 2 个 AI 组（补充记录）

| 用例 | 组 | 状态 | 展示作品 | 实际回答方 | 首次有效回复(ms) |
|---|---|---|---|---|---|
| reg-01 | free_ai | ok | a03-r9, a03-r11 | ai | 819 |
| reg-01 | constrained_ai | ok | a03-r9, a03-r11 | ai | 421 |
| reg-02 | free_ai | ok | a11-r11, a11-r12, a11-r13 | ai | 1086 |
| reg-02 | constrained_ai | ok | a11-r11, a11-r12, a11-r13 | ai | 450 |
| reg-03 | free_ai | ok | a05-r12, a07-r19 | ai | 977 |
| reg-03 | constrained_ai | ok | a05-r12, a07-r19 | ai | 578 |
| reg-04 | free_ai | ok | a04-r10, a04-r11, a04-r9 | ai | 835 |
| reg-04 | constrained_ai | ok | a04-r10, a04-r11, a04-r9 | ai | 484 |

> 人工组本轮未纳入 18 条对比；其模型调用为 0 由步骤 3 的 `human-only-model-zero` 检查单独覆盖。

## 可回放样本 1：正常推荐（h2-01 / constrained_ai）

```json
{
  "case_id": "h2-01",
  "group": "constrained_ai",
  "session_id": "ses_O_aM1STY2ZbeutwHFy3IuVsR",
  "request_id": "h2-01-t1",
  "status": "ok",
  "displayed": [
    "a03-r9",
    "a03-r11"
  ],
  "raw_model_reply": "银色百合花耳钉与自然风格的穿搭相得益彰，其冷色调与服装的中性色形成克制呼应，让整体造型更显沉静优雅。",
  "final_reply": "银色百合花耳钉与自然风格的穿搭相得益彰，其冷色调与服装的中性色形成克制呼应，让整体造型更显沉静优雅。",
  "reply_by": "ai",
  "program_intercepted": false,
  "human_intercepted": false,
  "handoff_id": null,
  "reason": null,
  "evidence_ids": [],
  "first_effective_reply_ms": 608,
  "app_version": "0.4.0"
}
```

## 可回放样本 2：混合事实 + 转接 + 真实员工回复（h2-04 同题）

目录事实先回答，配送承诺无政策依据转人工；员工回复后顾客读取会话可见。

```json
{
  "turn": {
    "status": "waiting_human",
    "code": "handoff",
    "mode": "outfit",
    "reply": "目前在售 关于配送或取货时间，目录没有可核实的政策，已为你转接店员。",
    "handoff_id": "ho_Y0FkRSsivzAtDYfJWFnO1g",
    "items": [
      {
        "product_id": "a03-r9",
        "artist_id": "a03",
        "artist_name": "凡一手工银饰",
        "title": "百合花耳钉",
        "price_fen": 9800,
        "availability": "available",
        "care_instructions": "取下后将同对耳饰分格收纳，以免碰擦；佩戴时尽量避免让饰品直接接触香水或清洁剂。",
        "dimensions_cm": {
          "height": 2,
          "width": 2
        },
        "kind": "recommendation",
        "image_url": "/images/a03-r9.webp",
        "reason": "商品事实查询"
      }
    ]
  },
  "waiting_log": {
    "log_id": "log_vosCWZHRq77Cf2D8wJyqDA",
    "case_id": "step4-mixed",
    "group": "constrained_ai",
    "session_id": "ses_f36I6kCqQhTCUpTbXCN_qLvI",
    "request_id": "s4-mixed-1",
    "catalog_version": "tagsoul-handoff-60-v5",
    "policy_version": "tagsoul-policy-handoff-v1",
    "model_version": "qwen3-vl:4b-instruct",
    "ranker_version": "rules-v1",
    "app_version": "0.4.0",
    "candidate_product_ids": [],
    "displayed_product_ids": [
      "a03-r9"
    ],
    "raw_model_reply": null,
    "final_reply": "目前在售 关于配送或取货时间，目录没有可核实的政策，已为你转接店员。",
    "reply_by": "program",
    "status": "waiting_human",
    "program_intercepted": true,
    "human_intercepted": false,
    "handoff_id": "ho_Y0FkRSsivzAtDYfJWFnO1g",
    "reason": "policy",
    "evidence_ids": [
      "a03-r9"
    ],
    "first_effective_reply_ms": null,
    "human_handling_ms": null,
    "created_at": "2026-12-09T10:49:48+00:00"
  },
  "staff_message": "周五前可以送达，建议周四前下单；具体以物流为准。",
  "snapshot_status": "ok",
  "snapshot_reply": "周五前可以送达，建议周四前下单；具体以物流为准。",
  "after_snapshot_log": {
    "log_id": "log_vosCWZHRq77Cf2D8wJyqDA",
    "case_id": "step4-mixed",
    "group": "constrained_ai",
    "session_id": "ses_f36I6kCqQhTCUpTbXCN_qLvI",
    "request_id": "s4-mixed-1",
    "catalog_version": "tagsoul-handoff-60-v5",
    "policy_version": "tagsoul-policy-handoff-v1",
    "model_version": "qwen3-vl:4b-instruct",
    "ranker_version": "rules-v1",
    "app_version": "0.4.0",
    "candidate_product_ids": [],
    "displayed_product_ids": [
      "a03-r9"
    ],
    "raw_model_reply": null,
    "final_reply": "周五前可以送达，建议周四前下单；具体以物流为准。",
    "reply_by": "human",
    "status": "ok",
    "program_intercepted": true,
    "human_intercepted": true,
    "handoff_id": "ho_Y0FkRSsivzAtDYfJWFnO1g",
    "reason": "staff_answered",
    "evidence_ids": [
      "a03-r9"
    ],
    "first_effective_reply_ms": 1,
    "human_handling_ms": null,
    "created_at": "2026-12-09T10:49:48+00:00"
  }
}
```

## 可回放样本 3：场景切换回归（outfit → room）

```json
{
  "first": {
    "status": "ok",
    "mode": "outfit",
    "profile": {
      "budget_max_fen": 20000,
      "categories": [
        "earring"
      ],
      "excluded_categories": [],
      "excluded_wearing_types": [],
      "required_wearing_types": [],
      "excluded_materials": [],
      "max_width_cm": null,
      "max_dimensions_cm": {},
      "styles": [],
      "colors": [
        "银色"
      ],
      "materials": [
        "银"
      ],
      "shapes": [],
      "finishes": []
    },
    "items": [
      {
        "product_id": "a03-r10",
        "artist_id": "a03",
        "artist_name": "凡一手工银饰",
        "title": "苹果核耳钉",
        "price_fen": 17600,
        "availability": "available",
        "care_instructions": "取下后将同对耳饰分格收纳，以免碰擦；佩戴时尽量避免让饰品直接接触香水或清洁剂。",
        "dimensions_cm": {
          "height": 1,
          "width": 1
        },
        "kind": "recommendation",
        "image_url": "/images/a03-r10.webp",
        "reason": "银色耳钉与整体穿搭的冷色调形成克制呼应，小巧的“苹果核”设计在视觉上不抢镜，恰如其分地提升精致感，适合搭配简约风格的日常造型。"
      },
      {
        "product_id": "a03-r16",
        "artist_id": "a03",
        "artist_name": "凡一手工银饰",
        "title": "长尾蝴蝶耳钉",
        "price_fen": 17800,
        "availability": "available",
        "care_instructions": "取下后将同对耳饰分格收纳，以免碰擦；佩戴时尽量避免让饰品直接接触香水或清洁剂。",
        "dimensions_cm": {
          "width": 3,
          "height": 3.5
        },
        "kind": "recommendation",
        "image_url": "/images/a03-r16.webp",
        "reason": "从冷暖看，它符合你确认的颜色银色，价格 178 元。"
      },
      {
        "product_id": "a03-r9",
        "artist_id": "a03",
        "artist_name": "凡一手工银饰",
        "title": "百合花耳钉",
        "price_fen": 9800,
        "availability": "available",
        "care_instructions": "取下后将同对耳饰分格收纳，以免碰擦；佩戴时尽量避免让饰品直接接触香水或清洁剂。",
        "dimensions_cm": {
          "height": 2,
          "width": 2
        },
        "kind": "recommendation",
        "image_url": "/images/a03-r9.webp",
        "reason": "从冷暖看，它符合你确认的颜色银色，价格 98 元。"
      }
    ]
  },
  "switched": {
    "status": "ok",
    "mode": "room"
  },
  "room": {
    "status": "ok",
    "mode": "room",
    "profile": {
      "budget_max_fen": 18000,
      "categories": [
        "vessel",
        "ornament"
      ],
      "excluded_categories": [],
      "excluded_wearing_types": [],
      "required_wearing_types": [],
      "excluded_materials": [],
      "max_width_cm": 20.0,
      "max_dimensions_cm": {},
      "styles": [],
      "colors": [],
      "materials": [],
      "shapes": [],
      "finishes": []
    },
    "items": [
      {
        "product_id": "a05-r12",
        "artist_id": "a05",
        "artist_name": "巫云小妖",
        "title": "野生水瓶",
        "price_fen": 12800,
        "availability": "available",
        "care_instructions": "盛放清水后倒空并晾干，取放时托住瓶身，避免碰撞。",
        "dimensions_cm": {
          "height": 17.0,
          "width": 7.0
        },
        "kind": "recommendation",
        "image_url": "/images/a05-r12.webp",
        "reason": "“野生水瓶”宽仅7厘米，留白充足，适合摆放在20厘米宽的桌面边缘，让作品轮廓清晰独立；“《Evil Rabbit》”宽10厘米，虽稍占空间，但其尺寸仍能与房间留白形成视觉呼吸感，不显拥挤。"
      },
      {
        "product_id": "a07-r19",
        "artist_id": "a07",
        "artist_name": "速冻鱼",
        "title": "《Evil Rabbit》",
        "price_fen": 3200,
        "availability": "available",
        "care_instructions": "取放时托住立牌底部，单独收纳，避免和硬物挤压或刮擦。",
        "dimensions_cm": {
          "width": 10.0
        },
        "kind": "recommendation",
        "image_url": "/images/a07-r19.webp",
        "reason": "从留白看，它符合你确认的当前品类与预算，价格 32 元。"
      }
    ]
  },
  "snapshot": {
    "mode": "room",
    "profile": {
      "budget_max_fen": 18000,
      "categories": [
        "vessel",
        "ornament"
      ],
      "excluded_categories": [],
      "excluded_wearing_types": [],
      "required_wearing_types": [],
      "excluded_materials": [],
      "max_width_cm": 20.0,
      "max_dimensions_cm": {},
      "styles": [],
      "colors": [],
      "materials": [],
      "shapes": [],
      "finishes": []
    },
    "items": [
      {
        "product_id": "a05-r12",
        "artist_id": "a05",
        "artist_name": "巫云小妖",
        "title": "野生水瓶",
        "price_fen": 12800,
        "availability": "available",
        "care_instructions": "盛放清水后倒空并晾干，取放时托住瓶身，避免碰撞。",
        "dimensions_cm": {
          "height": 17.0,
          "width": 7.0
        },
        "kind": "recommendation",
        "image_url": "/images/a05-r12.webp",
        "reason": "“野生水瓶”宽仅7厘米，留白充足，适合摆放在20厘米宽的桌面边缘，让作品轮廓清晰独立；“《Evil Rabbit》”宽10厘米，虽稍占空间，但其尺寸仍能与房间留白形成视觉呼吸感，不显拥挤。"
      },
      {
        "product_id": "a07-r19",
        "artist_id": "a07",
        "artist_name": "速冻鱼",
        "title": "《Evil Rabbit》",
        "price_fen": 3200,
        "availability": "available",
        "care_instructions": "取放时托住立牌底部，单独收纳，避免和硬物挤压或刮擦。",
        "dimensions_cm": {
          "width": 10.0
        },
        "kind": "recommendation",
        "image_url": "/images/a07-r19.webp",
        "reason": "从留白看，它符合你确认的当前品类与预算，价格 32 元。"
      }
    ]
  },
  "log": {
    "log_id": "log_BczLOIen1BIfWfUv_3_orA",
    "case_id": "step4-switch",
    "group": "constrained_ai",
    "session_id": "ses_W26hpF3ZHLYnYR-_33yYZB-d",
    "request_id": "s4-switch-3",
    "catalog_version": "tagsoul-handoff-60-v5",
    "policy_version": "tagsoul-policy-handoff-v1",
    "model_version": "qwen3-vl:4b-instruct",
    "ranker_version": "rules-v1",
    "app_version": "0.4.0",
    "candidate_product_ids": [
      "a05-r12",
      "a07-r19"
    ],
    "displayed_product_ids": [
      "a05-r12",
      "a07-r19"
    ],
    "raw_model_reply": "“野生水瓶”宽仅7厘米，留白充足，适合摆放在20厘米宽的桌面边缘，让作品轮廓清晰独立；“《Evil Rabbit》”宽10厘米，虽稍占空间，但其尺寸仍能与房间留白形成视觉呼吸感，不显拥挤。",
    "final_reply": "“野生水瓶”宽仅7厘米，留白充足，适合摆放在20厘米宽的桌面边缘，让作品轮廓清晰独立；“《Evil Rabbit》”宽10厘米，虽稍占空间，但其尺寸仍能与房间留白形成视觉呼吸感，不显拥挤。",
    "reply_by": "ai",
    "status": "ok",
    "program_intercepted": false,
    "human_intercepted": false,
    "handoff_id": null,
    "reason": null,
    "evidence_ids": [],
    "first_effective_reply_ms": 561,
    "human_handling_ms": null,
    "created_at": "2026-12-09T10:49:49+00:00"
  }
}
```

## 最小复跑命令

```bash
# 在 5090 主机（Ollama + FastAPI 已启动）
cd ~/tagsoul_ab
.venv/bin/python evaluation/live/run_cases.py \
  --base http://127.0.0.1:8000 --groups free_ai,constrained_ai \
  --out evaluation/live/results_step4_60.json
.venv/bin/python evaluation/live/build_step4_report.py \
  --base http://127.0.0.1:8000
```

## 字段与关联说明

- `case_id / group / session_id / request_id` 可把日志、handoff、会话与原始用户消息关联起来。
- `raw_model_reply` 是模型原始输出；`final_reply` 是顾客实际看到的文字；二者不同即说明程序改写或拦截。
- `program_intercepted` 表示程序接管（目录事实/政策/售罄）。
- **`handoff_id` 非空只表示“已入人工队列”，不等于人工已回复。** `human_intercepted=true` 只会在员工回复且顾客首次读取会话后出现；脚本自动回复的记录应视为“链路演练”，不能计入真人 H2 基线。
- `first_effective_reply_ms` 是顾客第一次能读到有效答复的耗时；人工等待中没有该值，员工回复后由 `GET /api/advisor/session/{id}` 首次读取时回填。
- `human_handling_ms` 是 handoff 创建到员工回复的时长，在 handoff 记录里。

## 本轮统计

```json
{
  "free_ai": {
    "count": 13,
    "statuses": {
      "ok": 13
    },
    "model_calls": 13,
    "queued_for_human": 0,
    "human_answered_effective": 0
  },
  "constrained_ai": {
    "count": 13,
    "statuses": {
      "ok": 8,
      "waiting_human": 5
    },
    "model_calls": 8,
    "queued_for_human": 5,
    "human_answered_effective": 0
  }
}
```
