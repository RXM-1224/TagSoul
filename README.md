<p align="center">
  <img src="assets/tagsoul-logo.jpg" alt="TagSoul Logo" width="240" />
</p>

# TagSoul 项目（A 后端 + B 前端）

一个可以直接跑的整站演示：60 件作品、12 位作者、真实模型顾问、店员转接和演示结账。

## 项目海报

[![TagSoul Poster](assets/tagsoul-poster.png)](assets/tagsoul-poster.pdf)

> 点击海报可查看高清原版 PDF：[assets/tagsoul-poster.pdf](assets/tagsoul-poster.pdf)

## 目录

| 目录 | 内容 |
|---|---|
| `TagSoul_AB_handoff/` | A 的 FastAPI 后端、60 件目录、SQLite 会话库、测试和交付文档 |
| `tagsoul-web-frontend B/` | B 的已构建网页，零依赖静态服务，把 `/api`、`/images` 反代到后端 |
| `start-demo.sh` | 一键检查后端、预检、启动前端 |

## 直接看效果

```bash
cd "/Users/rxm/Desktop/gzs Term 1/NLP/TagSoul  FP/project"
./start-demo.sh
```

浏览器会打开 **http://127.0.0.1:4173**。

后端在 `127.0.0.1:8000`（同时监听 Tailscale `100.121.252.16:8000`）；Mac 通过 SSH 隧道调用 5090 上的 `qwen3-vl:4b-instruct`。

## 先看什么

- 首页 →「让小鬼帮我挑」→ 输入「自然一点的银色耳钉，120 元以内」；
- 点「加入方案」，看右侧预算；
- 输入「这个能打八折并留货吗」，到 `/staff` 用部署 token 回复；
- `/catalog` 看 60 件，任选作品进详情，再走演示结账。

店员 token 在 `~/Library/Application Support/TagSoul Advisor/runtime.json` 的 `TAGSOUL_STAFF_TOKEN`；**不是**前端提示里的 `tagsoul-dev-staff`。

## 验证

```bash
cd TagSoul_AB_handoff
.venv/bin/python -m pytest -q          # 86 passed
cd "../tagsoul-web-frontend B"
node check-backend.mjs http://127.0.0.1:4173   # 8/8 PASS
```

## 文档

- [前后端联调：拓扑、启动、截图、已知限制](TagSoul_AB_handoff/docs/FRONTEND_INTEGRATION.md)
- [交付报告（当前 0.5.4 见第 12 节）](TagSoul_AB_handoff/DELIVERY_REPORT.md)
- [B / C 接口契约](TagSoul_AB_handoff/docs/B_C_HANDOFF.md)
- [问题清单](TagSoul_AB_handoff/docs/ISSUES.md)
- [截图索引](TagSoul_AB_handoff/evaluation/ui_shots/README.md)
