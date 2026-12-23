# 前后端联调与演示（0.5.4）

日期：2026-12-14　部署机：Mac　后端：`0.5.4`　目录：`tagsoul-handoff-60-v5`

## 一句话状态

前端 `tagsoul-web-frontend B` 已接到本机 A 后端：浏览器打开 `http://127.0.0.1:4173`，同一局域网可打开 `http://10.31.76.156:4173`；页面里的目录、作品图、顾问对话、店员队列和演示结账全部走同一个后端；店员入口默认接通（`TAGSOUL_HANDOFF_ENABLED=1`）。预检 8/8 PASS，真实模型回复已经跑通。

### 源码已补齐（2026-12-14）

`project/tagsoul-web-frontend B` 已从桌面的源码包补入 `src/`、`public/`、`package.json`、Vite/TS 配置、README、`serve.py`、`SOURCE.md` 等；桌面的 zip 已删除。补齐后保留 A 侧 `history` 刷新恢复补丁，并按最新要求恢复消费者页“店员入口”，dist 与源码都已同步，细节见前端目录的 `LOCAL_PATCHES.md`。当前 dist 脚本为 `index-CoRip8-y.js?v=handoff1`。

## 架构

```text
浏览器
  │  http://127.0.0.1:4173
  ▼
serve.mjs（B 的零依赖静态服务）
  ├─ /              dist 里的页面
  ├─ /api/*   ────► 127.0.0.1:8000  uvicorn（A 后端）
  ├─ /images/* ───► 127.0.0.1:8000  /images
  └─ /readyz  ────► 127.0.0.1:8000  /readyz
                              │
                              ├─ catalog.sqlite / advisor_sessions.sqlite
                              └─ SSH 隧道 127.0.0.1:19134 → gzd Ollama
                                 qwen3-vl:4b-instruct
```

后端同时监听 `100.121.252.16:8000`（Tailscale），给 B/C 的 API 直连用；前端代理只绑定本机 `4173`。

## 一键启动

在 `project/` 下：

```bash
./start-demo.sh              # 检查后端 → 联调预检 → 启动前端（默认 0.0.0.0）→ 打开浏览器
./start-demo.sh --no-open    # 不自动开浏览器
```

脚本会：

1. 检查 `http://127.0.0.1:8000/readyz`，必要时 `launchctl kickstart` 拉起 `com.tagsoul.advisor.api`；
2. 跑 `tagsoul-web-frontend B/check-backend.mjs`，不 PASS 就停；
3. 在 4173 启动 `serve.mjs`，端口已占用则直接打开现有页面。

手动方式：

```bash
# 终端 1：后端（若 LaunchAgent 没在跑）
cd TagSoul_AB_handoff
.venv/bin/uvicorn tagsoul_advisor.app:app --host 0.0.0.0 --port 8000

# 终端 2：前端
cd "tagsoul-web-frontend B"
node serve.mjs
```

打开 `http://127.0.0.1:4173`；手机/另一台电脑打开 `http://<Mac 局域网 IP>:4173`（本机当前为 `10.31.76.156`）。

## 本次实测

| 项 | 结果 |
|---|---|
| 后端能力 | `app=0.5.4`、`catalog=tagsoul-handoff-60-v5`、`model=qwen3-vl:4b-instruct`、`ranker=rules-v1`、`image_support=true` |
| 后端测试 | **88 passed**（`python -m pytest -q`） |
| 前端直连预检 | **8/8 PASS** |
| 前端代理预检 | **8/8 PASS**（`node check-backend.mjs http://127.0.0.1:4173`） |
| 顾问首轮 | 真实模型回复，2 件候选，`a03-r9` 百合花耳钉 ¥98 在预算 120 内 |
| 加入方案 | 已选 1 件、合计 ¥98、剩余 ¥22 |
| 人工转接 | “打八折并留货” → 工单 1 PENDING，`budget_max_fen=12000`，店员回复回到同一会话 |
| 结账页 | `/checkout?product=a03-r9` 正常，演示付款不扣款 |
| 移动端 | 390×844 下 `innerWidth=390`、`scrollWidth=390`，无横向溢出 |

预检原始结果：`evaluation/ui_shots/handoff-check-frontend.json`。

## 页面地图

| 路径 | 作用 |
|---|---|
| `/` | 首页 |
| `/catalog` | 60 件作品、筛选、分类 |
| `/product/:id` | 作品详情 |
| `/artist/:id` | 作者页 |
| `/advisor` | 小鬼顾问、推荐卡、方案与预算 |
| `/staff` | 店员队列、回复、运行时验收信息 |
| `/checkout?product=:id` | 演示结账 |

## 60 秒演示路线

1. 首页点「让小鬼帮我挑」，进 `/advisor`；
2. 选「搭配穿着」，输入「自然一点的银色耳钉，120 元以内」；
3. 等模型回复，点第一张卡的「加入方案」，右侧出现 1 件 / ¥98 / 剩余 ¥22；
4. 继续输入「这个能打八折并留货吗」；
5. 另开一个标签页进 `/staff`，用 `runtime.json` 里的 `TAGSOUL_STAFF_TOKEN` 登录，看到 1 PENDING；
6. 在店员页回复「这款可以九折，现货 2 件，可以留到本周六 18:00。八折不行，最低九折。」；
7. 回到 `/advisor`，等 2–3 秒，店员回复会出现在同一会话；
8. `/catalog` 看 60 件与筛选，任选一件进详情，再点「带它回去」到演示结账。

## 店员口令

**不要用 HANDOFF.md 里的默认口令。** 本机部署在 `~/Library/Application Support/TagSoul Advisor/runtime.json` 里设置了自定义 `TAGSOUL_STAFF_TOKEN`；默认值 `tagsoul-dev-staff` 会得到 `a valid staff token is required`。

这是前端提示文案与实际配置不一致的问题，已记入 [ISSUES.md](ISSUES.md)。演示时从 runtime.json 读当前值；不要把 token 写进交付文档或截图。

## 效果图

| 页面 | 截图 |
|---|---|
| 首页 | ![首页](../evaluation/ui_shots/home.png) |
| 目录 | ![目录](../evaluation/ui_shots/catalog.png) |
| 顾问：完整一轮 | ![顾问](../evaluation/ui_shots/05-advisor-conversation.png) |
| 顾问：转接店员 | ![转接](../evaluation/ui_shots/06-advisor-handoff.png) |
| 店员：待处理 | ![店员](../evaluation/ui_shots/07-staff-queue.png) |
| 结账 | ![结账](../evaluation/ui_shots/09-checkout.png) |
| 刷新后的多轮历史 | ![历史](../evaluation/ui_shots/11-advisor-history.png) |

更多图和说明见 [ui_shots/README.md](../evaluation/ui_shots/README.md)。

## 已知限制

- **刷新历史已恢复**：`/api/advisor/session` 现在额外返回 `history`；B 的本地 dist 已改为优先渲染 `history`。旧会话的 `user_message` 为空，只能恢复补丁上线后的轮次；B 重新构建会覆盖这个 dist 补丁。
- **默认转店员**：`TAGSOUL_HANDOFF_ENABLED` 默认 `1`，政策/人工请求进入 `waiting_human`，消费者页 footer 有“店员入口”。需要关闭时设 `0` 并重启后端。
- **店员页提示口令过期**：见上。
- **局域网访问**：`serve.mjs` 默认仍监听 `127.0.0.1:4173`；用同一目录的 `./start-lan.sh` 以 `0.0.0.0:4173` 启动后，手机访问 `http://10.31.76.156:4173`（IP 变化时用 `ipconfig getifaddr en0` 重查）。`/api`、`/images` 由前端代理到 `127.0.0.1:8000`，不需要改后端地址；后端 `TAGSOUL_COOKIE_SECURE` 保持 `0`。详见 `docs/LAN_ACCESS.md`。
- **结账是演示**：不扣款、不发货，只登记联系方式。
- **H2 三组没有页面切换入口**：分组由后端创建会话时固定；页面统一显示 AI/等待/店员回复。
- **图片上传依赖后端开关**：当前 `TAGSOUL_IMAGE_SUPPORT=1`，可用；换后端要确认。

## 排障

```bash
# 后端是否活
curl -s http://127.0.0.1:8000/readyz

# 模型是否被 Ollama 看到
curl -s http://100.121.252.16:8000/api/advisor/capabilities | python3 -m json.tool

# 前端代理是否通
curl -s http://127.0.0.1:4173/api/products | head -c 200

# 后端日志
tail -50 ~/Library/Application\ Support/TagSoul\ Advisor/logs/api.stderr.log

# 前端端口被占
PORT=4180 node serve.mjs
```
