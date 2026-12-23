# TagSoul A 模块交付报告（步骤 1–4 + 5/6 接口）

版本：`0.5.4`　更新：2026-12-14　服务：本机 `http://127.0.0.1:8000` / Tailscale `http://100.121.252.16:8000`

> 第 1–11 节保留 0.4.0 至 0.5.2 的历史记录。当前 0.5.4 的前后端合并部署、真实网页效果与复现方式见第 12 节。

## 0. 结论

- **当前（0.5.4，2026-12-14）**：B 的前端已接到本机 A 后端，`http://127.0.0.1:4173` 可走通首页→目录→顾问→加入方案→结账；**默认转店员**（`TAGSOUL_HANDOFF_ENABLED=1`，消费者页有“店员入口”），刷新后逐轮历史已恢复；**88 tests passed**，前端代理预检 **8/8 PASS**。
- **5090 初始无人使用**：两张 RTX 5090 均 0 MiB、0%、无计算进程；现在是本项目 Ollama 在使用。
- 已实现并部署步骤 1–4：单轮推荐、多轮会话、自然语言首条房间意图、自然语言“第二件”、三组固定、H2 店员队列、案例级日志与版本冻结。
- **目录已切换为 60 件/12 作者（`tagsoul-handoff-60-v5`）**；0.4.0 时**单元测试 46 passed**（Mac 与 gzd）；**步骤 3 检查 10/10**；**步骤 4 18 条 H2 + 8 条回归记录 26/26**；**B/C 契约冒烟 8/8**；并发/访客隔离/step-2 探针 0 failures。
- 步骤 5 的图片链路已真实跑通（确认后才写偏好、可纠正）；BGE 只交了可替换接口与回退，未训练/未建真实索引。步骤 6 的接口契约已整理；B 的真实页面已于 2026-12-14 完成本机联调（见第 12 节），C 的内容确认和 H2 真人基线仍待现场验收。

## 1. 环境

| 项 | 值 |
|---|---|
| GPU | `gzd` / `10.22.114.9`，2×RTX 5090（各 32607 MiB） |
| 代码 | `~/tagsoul_ab`（本地副本 `project/TagSoul_AB_handoff`） |
| Python | `.venv`（uv 创建，Python 3.12.3） |
| Ollama | 0.40.21，`~/opt/ollama/bin/ollama serve`，`127.0.0.1:11434` |
| 模型 | `qwen3-vl:4b-instruct`（主），`qwen3:1.7b`（备用） |
| 服务 | `uvicorn tagsoul_advisor.app:app`，`0.0.0.0:8000` |
| 存储 | `catalog.sqlite`（目录只读）、`advisor_sessions.sqlite`（会话/队列/日志） |

## 2. 启动与停止

```bash
# Ollama（未运行时）
ssh gzd 'pgrep -x ollama >/dev/null || (setsid ~/opt/ollama/bin/ollama serve > ~/opt/ollama/ollama.log 2>&1 < /dev/null &)'

# 顾问服务：停止与启动必须分成两条 ssh 命令
ssh gzd 'pkill -f "[u]vicorn tagsoul_advisor"'
ssh gzd 'cd ~/tagsoul_ab && TAGSOUL_IMAGE_SUPPORT=1 setsid -f .venv/bin/uvicorn tagsoul_advisor.app:app --host 0.0.0.0 --port 8000 > logs/server.log 2>&1 < /dev/null'

# 健康检查
curl -s http://10.22.114.9:8000/api/advisor/capabilities | python3 -m json.tool

# 释放 5090（停止 Ollama）
ssh gzd 'pkill -x ollama'
```

注意：`TAGSOUL_IMAGE_SUPPORT` 只认 `1`；`setsid -f` 可避免 ssh 挂在子进程上。

## 3. 配置

| 变量 | 默认 | 说明 |
|---|---|---|
| `TAGSOUL_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama 地址 |
| `TAGSOUL_MODEL` | `qwen3-vl:4b-instruct` | 主模型 |
| `TAGSOUL_DEFAULT_GROUP` | `constrained_ai` | 默认 H2 组 |
| `TAGSOUL_STAFF_TOKEN` | `tagsoul-dev-staff` | 店员 token（上线必换） |
| `TAGSOUL_TEST_TOKEN` | `tagsoul-dev-test` | 测试组覆盖 token |
| `TAGSOUL_IMAGE_SUPPORT` | `false` | 是否把图片交给模型，`1` 开启 |
| `TAGSOUL_RANKER` | `rules` | `rules` / `bge` |
| `TAGSOUL_BGE_INDEX` | 空 | BGE 索引路径；缺失时自动回退 `rules-v1-bge-fallback` |
| `TAGSOUL_CORS_ORIGINS` | localhost:3000/5173 | 逗号分隔 |

## 4. 接口

| 方法/路径 | 说明 |
|---|---|
| `POST /api/advisor/turn` | multipart `payload` + 可选 `image`；推荐/选择/切换/探索/重置/转接 |
| `GET /api/advisor/session/{id}` | 会话快照，按访客 cookie 校验；店员回复后返回 `answered` |
| `GET /api/advisor/capabilities` | 应用/目录/政策/模型/排序器版本、组、状态 |
| `GET /api/staff/handoffs?status=pending` | 店员待办 |
| `POST /api/staff/handoffs/{id}/reply` | 店员回复（幂等） |
| `GET /api/advisor/logs` | 案例级日志（staff 或 test token） |
| `GET /api/products` 等 | C 目录接口，同 app 挂载 |
| `GET /images/{file}` | 商品图 |

请求/响应、错误码、B 前端清单见 [docs/B_C_HANDOFF.md](docs/B_C_HANDOFF.md)。

## 5. 验证结果

### 5.1 单元测试

```bash
./.venv/bin/python -m pytest -q        # 46 passed
ssh gzd 'cd ~/tagsoul_ab && .venv/bin/python -m pytest -q'  # 46 passed
```

覆盖：目录过滤/排序/事实问答、售罄、预算切换、选择/重复/移除/序号、首条房间意图、组固定、转接队列与幂等、human_only 零模型、幂等与冲突、访客隔离、抽取失败重试、解释失败仍出卡、图片确认/纠正、模式错配、日志权限。

### 5.2 真实模型回归（gzd）

```bash
ssh gzd 'cd ~/tagsoul_ab && .venv/bin/python evaluation/live/run_cases.py \
  --base http://127.0.0.1:8000 --groups free_ai,constrained_ai \
  --out evaluation/live/results_step4_60.json'
# 26/26 passed（9 H2 × 2 组 + 4 回归 × 2 组）
```

数据验收：60 件 / 12 作者；59 available、1 sold_out（`a12-r9`）；仅 `a01-r16` 无标价；60 张商品图 HEAD 全部 200。

关键真实结果：h2-01 首选 `a03-r9`（9800，作者 a03），`a03-r11`（11600，颜色未记录）作为允许备选；h2-02 价格/现货来自目录；h2-03 `a12-r9` 售罄；h2-04/05/06/08/09 constrained 转接且保留商品卡；h2-07 宽 7cm/保养；h2-09 `a01-r16` 售价未记录、不编造价格；reg-01 预算 200→120 首选 `a03-r9`；reg-02 排除耳针后展示 a11 允许列表；reg-03 房间 180/宽 20 只 `a05-r12+a07-r19`；reg-04 300 元项链展示 a04/a06/a08 允许列表。

### 5.3 首轮场景识别边界（0.4.0）

首轮未显式传 `mode` 时，场景判定顺序为：

1. 明确穿搭词（耳钉/项链/戒指/耳饰/佩戴/给自己/送人）→ `outfit`；
2. 明确房间词（房间/书桌/餐边/角落/摆件/花瓶/墙面/客厅/书架等）→ `room`；
3. 以上都没有时采用模型返回的 `scene_hint`；
4. 模型也返回 `null`、但句子里已有预算/风格/颜色等可执行偏好时，返回 `clarify/scene_clarification`，先问“给自己找配饰还是给房间找作品”，不先推荐。

复测“想给餐边一角添点色彩，180 元以内”：`mode=room`、预算 18000、推荐 `a05-r12`；复测“预算180元，自然一点”：先 `scene_clarification`，回答“房间”后会话切到 room 并继续问品类/预算。

### 5.4 步骤 3 检查

```bash
.venv/bin/python evaluation/live/run_step3.py --base http://10.22.114.9:8000 --image /tmp/a03-r9.png
# 10/10 passed
```

覆盖：首条消息直接进入房间并持久化；自然语言“第二件”取实际展示作品；按当前展示顺序加入清单；组创建后固定（human_only 切场景仍是 human_only）；纯人工日志无模型版本；政策转接 `request_id` 可关联、店员回复幂等、顾客快照可见；图片首轮只给线索，确认后才推荐。

### 5.5 步骤 4 证据

```bash
ssh gzd 'cd ~/tagsoul_ab && .venv/bin/python evaluation/live/build_step4_report.py --base http://127.0.0.1:8000'
```

产物：

- [evaluation/live/step4_report_60.md](evaluation/live/step4_report_60.md)：18 条 H2 + 8 条回归表、版本冻结、三个可回放样本、最小复跑。
- [evaluation/live/step4_logs_60.json](evaluation/live/step4_logs_60.json)：完整日志快照。
- 样本 1：h2-01 正常推荐（程序事实 + 模型解释）；样本 2：h2-04 混合事实 + 转接 + 真实员工回复；样本 3：outfit→room 场景切换。

### 5.6 交互与并发探针

```bash
ssh gzd 'cd ~/tagsoul_ab && .venv/bin/python evaluation/live/run_step2.py http://127.0.0.1:8000'
ssh gzd 'cd ~/tagsoul_ab && .venv/bin/python evaluation/live/run_concurrency.py http://127.0.0.1:8000'
# failures: []
```

选择/重复选/超预算/移除/切场景/探索卡，以及同 `request_id` 并发只执行一次、跨访客不重放。

### 5.7 B/C 契约冒烟

```bash
.venv/bin/python evaluation/live/run_contract.py --base http://10.22.114.9:8000
# 8/8 passed
```

覆盖 capabilities 版本/组、60 件目录与图片 200、无 token 覆盖组 403、员工队列/日志 401、非法 payload 422、图片 5MB 上限 413、跨访客会话 404。

## 6. 步骤 5 / 6 状态

- **步骤 5 图片**：已实现 `describe_image`、首轮 `clarify/image_confirmation`、确认/纠正；真实 PNG 验证通过。图片只提供有限线索，尺寸仍由用户填写。
- **步骤 5 BGE**：`tagsoul_advisor/ranking.py` 提供 `RuleRanker` 与 `HybridRanker` 接缝；没有真实 BGE 索引时自动回退 `rules-v1-bge-fallback`，不静默丢失版本。未训练小排序器，字段契约与替换点已留。
- **步骤 6**：接口契约、组进入方式、店员流程、日志关联、图片协议、B/C 清单已写入 [docs/B_C_HANDOFF.md](docs/B_C_HANDOFF.md)；`evaluation/live/run_contract.py` 8/8 通过。B 页面/C 整站不在本工作区，真实浏览器联调与下单未做，已列为待验证。

## 7. 文件

```text
project/TagSoul_AB_handoff/
├── tagsoul_advisor/
│   ├── __init__.py       # 0.4.0
│   ├── app.py            # 路由、cookie、组、店员、日志
│   ├── config.py         # Settings / 环境变量
│   ├── model.py          # Ollama 抽取/解释/自由回答/图片
│   ├── models.py         # Payload / Extraction / Profile / ImageClues
│   ├── ranking.py        # rules-v1 / BGE 接缝
│   ├── service.py        # 工作流、序号、转接、日志、幂等
│   └── store.py          # 会话/请求/队列/日志
├── tests/                # 46 tests
├── evaluation/
│   ├── cases.jsonl
│   ├── live/{run_cases,run_step2,run_step3,run_step4 报告,run_contract,run_concurrency}.py
│   └── live/{results_step3_60.json,results_step4_60.json,step4_report_60.md,step4_logs_60.json}
├── docs/{ISSUES,B_C_HANDOFF}.md
├── DELIVERY_REPORT.md
└── requirements.txt
```

## 8. 已知限制 / 待联合验证

1. 单 uvicorn worker；并发锁是进程内的，横向扩容需跨进程锁/队列。
2. 店员 token 是开发默认值，上线必须换；B 地址是局域网/VPN，跨网需反代 + HTTPS。
3. `qwen3:1.7b` 未做完整回归；主链路用 4B。
4. BGE 仅接口与回退，未建真实向量索引、未训练小排序器。
5. 图片默认关闭；开启后单张、≤5MB，尺寸不能从图片推断。
6. B 的真实页面与 C 的整站结算未联调；`docs/B_C_HANDOFF.md` 已列出前端接入清单与 C 的二次校验要求。
7. 4B 解释文案有波动；价格/库存/尺寸/政策由服务端控制。
8. 旧 12 件 `data/`、旧目录 DB 和旧证据文件已按用户要求删除，本地不能直接回退到 12 件快照；回退需从团队版本库/原始交接包恢复。

## 9. A 0.5.0 改进与复测

现有交付报告上半部分保留 0.4.0 的历史部署证据。以下记录对应 2026 年 12 月 10 日的 0.5.0 改动。

- **BGE 真索引**　通过团队 5090 的 Ollama 生成 v5 的 60 个 1024 维作品向量。索引版本为 `bge-m3-tagsoul-handoff-60-v5-790764642607`。用测试向量验证重新排序、索引缺失、目录错版、模型 digest 错版、索引维数错、编码超时和查询维数错。每次回退保留原规则候选，并记录实际版本和原因。
- **合成试训**　固定种子 42，47 个任务、188 对规则合成样本，其中 47 对平局。111 对非平局用于训练，10 个留出任务含 30 对非平局。规则 23/30、BGE 混合 19/30、学习版 30/30。该留出集针对规则与合成标签的分歧抽样，结果用于验证训练和推理。模型已经由排序器加载并打分。文件在 `evaluation/artifacts/`，来源均标为 `rule_synthetic`。实际顾客偏好效果待真人留出数据验证。
- **运行改进**　增加 readiness、顾问回合并发上限、按活跃使用者回收请求锁、可选 Secure Cookie 与独立凭据检查、店员自填别名，以及 SQLite 快照工具和单 worker 部署模板。用临时快照恢复会话、60 件作品及 12 位作者。
- **验证**　本地 56 项测试通过。使用真实 5090 Ollama 的本机预览服务通过 8/8 接口检查、26/26 自动回放，记录在 `evaluation/artifacts/hybrid_smoke_v5.json`。预览日志确认实际使用了 BGE。26/26 是脚本对字段与转接预期的检查结果，H2 的商业承诺错误率仍需逐案判分。接口验收用的店员回复和合成偏好均属于测试。
- **联合验收**　团队正式服务的发布、Linux 用户服务自动恢复演练、B 的真实网页和手机、3 张房间加 3 张穿搭授权图、C 的内容确认和 H2 真人基线仍待现场验收。规则继续作为默认交付；BGE 或合成模型可以在独立测试实例显式选择。

## 10. A 0.5.1 合并、复测与剩余验收

2026 年 12 月 11 日。以项目内 A 0.5.0 为基底合入桌面交接版的商品问答、人工转接和 [H2 30 题材料](evaluation/h2_30/README.md)。保留 0.5.0 的 BGE 索引、合成小排序器和运行能力。目录 SQLite 和素材沿用 v5。

- **顾问功能**　加入商品多字段问答、同名澄清、两规格比价、最近询问商品的多轮指代，以及留货、取货、退款和明确人工请求的转接。明确颜色条件进入候选过滤，软偏好继续参与排序，未匹配备选标明目录颜色依据。
- **实际验证**　72 项自动测试，8/8 接口检查，8/8 旧回归，30 题两个 AI 组共 60/60 脚本断言通过。两组均用同一台 5090 上的模型和规则排序。BGE 与小排序器在另外两次预览中从日志核实运行且无回退。人工接手原会话回复已通过 API 模拟演练。
- **H2 初评**　同题人工存档 25/30，自由 AI 15/30，受约束 AI 30/30。受约束组九条应转接全部实际入队，自由组入队零条。实验沿用单一店员基线，AI 内容已逐案初评，独立复核待完成。原始答复、评分口径、偏差与复跑证据见 [合并版运行记录](evaluation/h2_30/merged_0_5_1_rules/README.md)。
- **A 部署**　正式入口核实仍运行 0.4.0。0.5.1 通过隔离预览。展台发布前完成备份、对齐正式凭据和网页访问域。发布后演练后端与 Ollama 恢复，验证旧会话读取、原会话回复与回退。
- **A+B 联调**　实际网页和手机验证房间、穿搭与人工接手三条旅程，检查作品及艺术家跳转、会话续接和真人回复渲染。图文若列入展台功能，须用已授权的 3 张房间图和 3 张穿搭图验证识别、确认或纠正、推荐更新，以及图片失败后继续走文字。
- **A+C 交付**　核对实际展示商品的署名、授权、价与库存。复核 H2 逐案评分，必要时加入留出题或更多店员。排序效果另用独立真人偏好比较。当前合成排序产物用于验证训练和接入。


## 11. A 0.5.2 Mac 联调修复

2026 年 12 月 11 日。Mac 顾问继续使用 5090 的 `qwen3-vl:4b-instruct` 和 `rules-v1`。普通用语「佩戴」不进入佩戴结构硬条件，读取旧会话时也清理这类无效值。明确指定或排除耳针时，确定性规则优先，同一回合只采纳用户提到的结构。

本地 75 项测试与 Mac 实例的 8 项 API 契约通过。从 Mac 通过 Tailscale 地址原句连跑 3 次，均推荐粉雾 `a04-r10`。「只要耳针」的三件候选均为耳钉，同会话随后改为「不要耳针」的三件候选均为耳钩，改预算后仍保留排除项。B 的设备连通与网页验收独立进行。最新地址见 [B / C 联调契约](docs/B_C_HANDOFF.md)。


## 12. 前后端合并演示（0.5.4，2026-12-14）

### 12.1 实际拓扑

```text
浏览器 http://127.0.0.1:4173
  └─ tagsoul-web-frontend B/serve.mjs
       ├─ /               dist 静态页面
       ├─ /api/*    ────► 127.0.0.1:8000  uvicorn（本机 A 后端）
       ├─ /images/* ────► 127.0.0.1:8000  /images
       └─ /readyz   ────► 127.0.0.1:8000  /readyz
                              └─ SSH 隧道 127.0.0.1:19134 → gzd Ollama
```

后端也监听 `100.121.252.16:8000`（Tailscale）供 B/C 直连 API。Mac 后端由 LaunchAgent `com.tagsoul.advisor.api` 管理，日志在 `~/Library/Application Support/TagSoul Advisor/logs/`。

### 12.2 复现

```bash
cd "/Users/rxm/Desktop/gzs Term 1/NLP/TagSoul  FP/project"
./start-demo.sh
# 或：./start-demo.sh --no-open
```

脚本依次检查 `/readyz`、跑 `check-backend.mjs`、在 4173 启动 `serve.mjs`。手动启动见 [前后端联调文档](docs/FRONTEND_INTEGRATION.md)。

### 12.3 实测结果

| 项 | 结果 |
|---|---|
| 应用 / 目录 | `0.5.4` / `tagsoul-handoff-60-v5` |
| 模型 / 排序 | `qwen3-vl:4b-instruct` / `rules-v1` |
| `/readyz` | 200，catalog/sessions/ollama_model 均 true |
| 后端测试 | **88 passed** |
| 前端直连预检 | **8/8 PASS** |
| 前端代理预检 | **8/8 PASS** |
| 顾问首轮 | 真实模型回复，2 件，`a03-r9` ¥98 |
| 加入方案 | 1 件 / ¥98 / 剩余 ¥22 |
| 店员转接 | 默认开启；消费者页“店员入口”可回复原会话 |
| 移动端 | 390×844，`innerWidth=390`、`scrollWidth=390` |
| 结账 | `/checkout?product=a03-r9` 正常，演示付款 |

预检原始 JSON：`evaluation/ui_shots/handoff-check-frontend.json`。

### 12.4 页面与截图

演示顺序：首页 → 目录 → 作品详情 → 顾问首轮 → 加入方案 → 问“打八折并留货”得到不承诺的说明 → 演示结账。

截图目录：[evaluation/ui_shots](evaluation/ui_shots/README.md)。重点：

- `05-advisor-conversation.png`：完整一轮对话、模型解释、两件推荐、方案与预算；
- `06-advisor-handoff.png`：追问折扣留货后进入等待店员的转接状态；
- `07-staff-queue.png`：店员工单、VERIFIED 字段和 RUNTIME（APP 0.5.4 / OLLAMA READY）；
- `09-checkout.png`：演示结账；
- `10-mobile-home.png`：真实 390px 视口。
- `11-advisor-history.png`：刷新后恢复的多轮历史（用户句 + 每轮回复 + 卡片 + 不承诺回复）。

### 12.5 已知限制

- 刷新顾问页后逐轮历史已恢复：A 的 `GET /api/advisor/session` 返回 `history`，B 的本地 dist 已改为优先渲染 `history`；旧会话没有 `user_message` 日志，只能恢复系统上线后的轮次。
- 店员页提示的默认口令 `tagsoul-dev-staff` 与本机 `runtime.json` 的自定义 token 不一致；演示要从 runtime.json 取当前值，不要照 HANDOFF 默认口令输入。
- 前端默认只绑 `127.0.0.1:4173`；手机访问需 `HOST=0.0.0.0`，并且后端 `TAGSOUL_COOKIE_SECURE` 不能为 `1`。
- 结账为演示，不扣款、不发货；H2 三组没有页面切换入口，分组由后端创建会话时固定。

### 12.6 2026-12-14 补丁：恢复默认转接、恢复刷新历史

- **默认转店员**：`Settings.handoff_enabled` 默认 `True`，环境变量 `TAGSOUL_HANDOFF_ENABLED` 默认 `1`。政策/人工请求进入 `waiting_human`，消费者页 footer 有“店员入口”；店员在 `/staff` 回复后写回原会话。需要关闭时设 `0`，改为返回 `policy_unconfirmed` 并明确不承诺。
- **刷新历史**：`turn_logs` 新增 `user_message`、`mode` 并自动迁移；`GET /api/advisor/session` 新增 `history`（user/advisor/staff 条目，advisor 条目从 `displayed_product_ids` 重建卡片）。店员回复后仍保留“已为你转接”那一条，不再出现两条相同店员文本。
- **前端本地补丁**：`tagsoul-web-frontend B` 已补入完整源码；`dist/assets/index-CoRip8-y.js` 的会话恢复分支优先渲染 `history`，并恢复消费者页 footer 店员入口，缓存键 `?v=handoff1`。源码同步修改，详见 `tagsoul-web-frontend B/LOCAL_PATCHES.md`；桌面源码 zip 已删除。
- **验证**：`pytest -q` → 88 passed；真实浏览器首轮/多轮刷新均保留用户句与回复；政策问题进入 `waiting_human`，店员回复后写回原会话，history 含 staff 条目。
- **局域网访问**：新增 `tagsoul-web-frontend B/start-lan.sh`，用 `HOST=0.0.0.0 PORT=4173` 启动前端；当前 Mac 地址 `http://10.31.76.156:4173/advisor`。`/api`、`/images` 由 `serve.mjs` 代理到本机 `8000`，无需改后端或 `VITE_API_BASE`。详见 `docs/LAN_ACCESS.md`。
