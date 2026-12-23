# 心标 TagSoul · 网页端（B）

手作与日常的选物小店：作品目录、作者页、作品详情，一个叫「小鬼」的对话顾问，以及一套下单流程。

- 前端：React 19 + TypeScript + Vite 8 + Tailwind CSS 4 + React Router 7
- 后端：A 的 FastAPI 服务（契约 `0.5.2`，评审时 Mac 为 `0.5.4`），目录来自 C 的 60 件作品 / 12 位作者（`tagsoul-handoff-60-v5`，已换用收录修订版图片）
- 同源联调：`/api` 与 `/images` 由 Vite 代理到后端

## 架构

```
浏览器 ── localhost:5173 ──► Vite（前端 + 代理） ──┬── /api/*    ──► FastAPI :8000
                                                └── /images/* ──► FastAPI :8000
```

后端代码在 `.handoff2/TagSoul_AB_handoff/`（队友交付包，已 `.gitignore`）。`local_runner.py` 只把语言层换成确定性适配器，过滤、排序、政策校验、转人工、日志仍是 A 的原代码。

## 快速开始

```bat
start-all.cmd        :: 起后端 + 前端，并打开 http://localhost:5173
```

或分开：

```bash
start-backend.cmd    # 后端，首次会建 .venv-win 并装依赖
npm install && npm run dev
```

```bash
npm run build   # tsc -b + vite build
npm run lint
```

> 构建与 lint 只扫描 `src` 与 `index.html`。不要放开到根目录，否则会把 `.handoff2/`、`.shots/` 里上万张图扫进去。

## 后端地址

默认 `http://127.0.0.1:8000`，换机器时设环境变量即可：

```bat
set TAGSOUL_BACKEND=http://10.22.114.9:8000
npm run dev
```

## 给 A 的联调包

`handoff/tagsoul-web-frontend-for-A-2026-12-14.zip`（约 0.6 MB）：预构建 `dist` + 零依赖 `serve.mjs`（静态页 + `/api`、`/images`、`/readyz` 代理）+ `check-backend.mjs` 预检。A 解压后：

```bash
node check-backend.mjs   # 必须 PASS：0.5.4 / 60-v5 / readyz JSON / 非模板回复
node serve.mjs           # http://127.0.0.1:4173
./start-lan.sh           # 手机/另一台电脑：http://<Mac 局域网 IP>:4173
```

后端不在 8000 时用 `TAGSOUL_BACKEND=http://... node serve.mjs`。包内不含 `dist/images`，作品图走后端 `/images`；详细步骤见包内 `HANDOFF.md`。

## 接口

| 路径 | 用途 |
| --- | --- |
| `GET /api/products` / `{id}` | 目录与详情 |
| `GET /api/artists` / `{id}` | 作者与 `product_ids` |
| `POST /api/advisor/turn` | multipart：`payload` JSON + 可选图片 |
| `GET /api/advisor/session/{id}` | 恢复会话、轮询店员回复 |
| `GET /api/advisor/capabilities` | 版本与组 |
| `GET /api/staff/handoffs?status=pending` | 店员待办（`X-TagSoul-Staff-Token`） |
| `POST /api/staff/handoffs/{id}/reply` | 店员回复 |
| `GET /images/{file}` | 作品图 |

### 契约要点

- 请求带 `credentials: 'include'`，会话绑 `tagsoul_visitor` cookie。
- 首轮不传 `session_id`；`request_id` 用 `crypto.randomUUID()`，重试沿用。
- `items[]` 自带 `title / artist_name / availability / dimensions_cm / kind`，前端不再查目录。
- `status`：`ok / clarify / waiting_human / retryable_error`；等待店员时每 2–3 秒轮询。
- 店员口令默认 `tagsoul-dev-staff`，上线必换。

## 视觉语言

关键词：**Swiss editorial 版式 + 粗陶材质**。

- **网格**：12 栏 + 1px 细线；首页 92px 大衬线标题，目录按品类分段、四列大图，详情页 7/5 分栏。
- **配色**：陶土米褐 `#F3EDE2`、墨色 `#1B1A1F`、灰 `#6F6A62`、细线 `#D5CAB7`；唯一强调色紫灰 `#6E5A8C`，用在价格、编号与选中态。
- **字体**：标题与主要说明用宋体，编号与数据等宽；正文 14–15px，辅助 11–12px，不再用 9–10px 小字。
- **留白**：章节之间 96–144px，作品之间大间距，不加卡片边框，只用一条细线收尾。
- **质感**：`body::before` 保留纸纹与颗粒（opacity 0.78）；`.carved-mark` 让 logo 以 900px 浮雕水印出现在首屏。
- **动效**：`[data-reveal]` + IntersectionObserver，进入视口上浮淡入，1.2 秒兜底显示；遵守 `prefers-reduced-motion`。
- **验收信息**：APP / CATALOG / MODEL / RANKER / OLLAMA 只放在 `/staff` 页底部；消费者页脚不显示内部模型状态。

改样式时优先动 `src/index.css` 的 `@theme`、`[data-reveal]` 与 `.carved-mark`。
## 页面

| 路由 | 内容 |
| --- | --- |
| `/` | 品牌首页：水印标志、主张、精选、三步说明、作者索引 |
| `/catalog` | 按品类分段的全部作品，含库存 / 价格 / 品类 / 颜色 / 材质 / 风格筛选 |
| `/product/:id` | 作品详情：尺寸、佩戴、保养、作者，以及购买入口 |
| `/artist/:id` | 作者自述与全部作品 |
| `/advisor` | 与「小鬼」对话：偏好、方案、推荐卡、等待店员 |
| `/checkout` | 下单与付款（演示流程） |
| `/staff` | 店员接手与回复 |

## 付款流程（演示）

作品详情页点「现在就带走」→ `/checkout?product=…`：

1. 左侧订单摘要（作品、数量、合计）；
2. 右侧收件信息（收件人 / 手机号 / 省市区 / 详细地址 / 留言）与支付方式（微信 / 支付宝 / 银行卡）；
3. 提交后进入确认页，生成一个演示订单号。

**不接真实支付**：不扣款、不发货，页面底部明确标注。要接真实支付，需要在后端新增下单与支付回调接口。

## 演示脚本

1. 首页 →「和 小鬼 聊聊」→「自然一点的银色耳钉，120 元以内」；
2. 点「把……放进方案」→ 看右侧方案与预算；
3. 说「不戴耳针」或「换个方向」→ 结果变化；
4. 「这个能打八折并留货吗」→ 等待店员；到 `/staff`（口令 `tagsoul-dev-staff`）回复，回顾问页等 2–3 秒；
5. 作品页 →「现在就带走」→ 填表 → 确认支付 → 订单完成；
6. `/catalog` 检查新图与分组。

## 打不开页面时

前端（5173）和后端（8000）是两个进程，任一没起都会打不开或没有数据。

- 一直开着：双击 `start-all.cmd`；
- 只有页面没有作品：后端没起，运行 `start-backend.cmd`；
- 端口占用 / `vite:command-lock`：结束占用 5173 的进程，或用脚本（自带 `--bypass-lock`）。

## 改页面 vs 出静态包

| 用途 | 怎么起 | 地址 |
| --- | --- | --- |
| 边改边看 | `npm run dev` / `start-all.cmd` | 5173 |
| 给人看 / 冻结版本 | `publish.cmd`（build + preview） | 4173 |

`dist/` 需要 `/api` 与 `/images` 有后端；纯静态托管会 404。

## 已知限制

- 本机没有 Ollama，`local_runner.py` 用规则适配器代替模型；A 的 5090 环境用 `uvicorn tagsoul_advisor.app:app` 即真实模型，前端不用改。给 A 的联调包见上节，`check-backend.mjs` 通过后再演示。
- 付款是前端演示流程，没有订单库与支付回调。
- 目录图片已按 C 的修订版替换；同底色归组尚未做（现按品类分段）。
- 真机与展台验收未做。

## 验收对照

- [x] 首页、目录、详情、作者、顾问、店员、付款七个页面
- [x] 60 件真实作品与修订图片
- [x] 双场景对话、改口、排除、方案、转人工
- [ ] 接 5090 真实模型复跑
- [ ] 手机与展台真机验收
