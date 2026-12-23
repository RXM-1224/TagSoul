# TagSoul 前端交付包（给 A）

这是 B 的网页端，已经构建好。**不需要 `npm install`，也不需要构建**，有 Node 就能跑。

## 包里有什么

| 文件 | 用途 |
| --- | --- |
| `dist/` | 已构建的网页（作品图不打包，走你的 `/images`） |
| `serve.mjs` | 零依赖静态服务 + `/api`、`/images` 反向代理 |
| `check-backend.mjs` | 打开网页前的联调预检 |
| `serve.py` / `check_backend.py` | 同样的功能，Python 标准库版（没有 Node 时用） |
| `start.sh` / `start.cmd` | 一键启动 |
| `HANDOFF.md` | 本说明 |

要求：Node **18.17+** 或 Python **3.9+**（二选一）。

## 先决条件

1. 你的 **0.5.4** 后端已经在 `127.0.0.1:8000` 跑起来；
2. 5090 的 Ollama 已接上，`/readyz` 返回 **200**；
3. 没有把 `TAGSOUL_COOKIE_SECURE` 设成 `1`（手机验收会丢 cookie）。

## 三步

```bash
# 进入解压出来的目录（名字以实际为准）
cd 解压出来的目录

# 1. 先预检：版本、目录、/readyz、顾问一轮、作品图
node check-backend.mjs

# 2. 预检 PASS 后再启动
node serve.mjs
```

浏览器打开 **http://127.0.0.1:4173**。

## 没有 Node？用 Python 版

你的 Mac 有 Python 3.12，直接：

```bash
python3 check_backend.py
python3 serve.py
```

功能与 Node 版一致；改端口/后端同样用 `PORT`、`TAGSOUL_BACKEND` 环境变量。

如果预检有 `FAIL`，先别打开网页，按提示修：

- **应用版本不是 0.5.4**：你连的是旧入口，换成 0.5.4；
- **`/readyz 503`**：Ollama 或 Mac→5090 的 SSH 隧道没通；
- **回复是「《…》符合你确认的…」**：后端没接真模型（可能跑的是 `local_runner`）。

## 后端不在 8000

```bash
TAGSOUL_BACKEND=http://127.0.0.1:8001 node serve.mjs
TAGSOUL_BACKEND=http://127.0.0.1:8001 node check-backend.mjs
```

也可以把地址作为参数：`node check-backend.mjs http://127.0.0.1:8001`。

## 手机 / 同局域网

```bash
HOST=0.0.0.0 node serve.mjs
```

手机访问 `http://<你的局域网 IP>:4173`。前提是后端没开 `TAGSOUL_COOKIE_SECURE=1`。

## 页面

`/` 首页、`/catalog` 目录、`/product/:id` 详情、`/artist/:id` 作者、`/advisor` 顾问、`/staff` 店员、`/checkout` 演示付款。

店员口令由后端 `TAGSOUL_STAFF_TOKEN` 决定；开发默认值见后端启动说明。

## 建议的演示脚本

1. 首页 →「和 小鬼 聊聊」→「自然一点的银色耳钉，120 元以内」；
2. 「把……放进方案」→ 看右侧方案与预算；
3. 说「不戴耳针」或「换个方向」→ 结果变化；
4. 说「这个能打八折并留货吗」→ 等待店员；到 `/staff` 回复，回顾问页等 2–3 秒；
5. 作品页 →「现在就带走」→ 填表 → 确认支付（演示）；
6. `/catalog` 检查 60 件与图片。

验收信息在 `/staff` 页底部（APP / CATALOG / MODEL / RANKER / IMAGE / OLLAMA），消费者页脚不显示内部状态。

## 请回传给我

- `handoff-check.json`（PASS 的那次）；
- 顾问页一句**模型回复** + 截图，以及 `/staff` 底部的运行信息（APP / OLLAMA READY）；
- 手机端截图（如果测了）；
- 终端 / 浏览器控制台的报错原文；
- 你实际用的后端地址、启动命令、时间。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `EADDRINUSE` | `PORT=4180 node serve.mjs` 换端口 |
| 页面能开，顾问报 502 | 后端没起或端口不对；看启动时打印的「API / 图片后端」 |
| 作品图 404 | 后端 `TAGSOUL_IMAGE_DIR` 没指对；前端把 `/images` 转给你 |
| 会话串了 | 换过后端就清一次 cookie 和 `localStorage` 的 `tagsoul.session:*` |
| 首轮很慢 | 4B 模型冷启动，5–20 秒正常；超过 30 秒看 Ollama 日志 |
| `/readyz 503` | `ollama list` 要有 `qwen3-vl:4b-instruct`；Mac 的 SSH 隧道要活着 |

## 已知限制（演示时别承诺）

- 付款是前端演示，不扣款、不发货；
- H2 三组后端支持，但页面没有切换入口；
- 图片上传是否生效取决于后端 `TAGSOUL_IMAGE_SUPPORT=1`；
- 作品图底色尚未统一。
