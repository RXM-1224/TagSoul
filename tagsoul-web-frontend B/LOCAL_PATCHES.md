# 本地补丁说明（A 侧联调）

2026-12-14 已从这个包补入完整前端源码、`public/`、构建配置和文档。除原包内容外，本目录有两处 A 侧联调补丁：

1. **刷新恢复逐轮历史**
   - `GET /api/advisor/session/:id` 返回 `history` 时，前端按 `user / advisor / staff` 重铺，而不是只显示 `reply`。
   - `dist/assets/index-CoRip8-y.js` 已手工替换恢复分支；`dist/index.html` 的脚本缓存键为 `?v=handoff1`。
   - 源码也已同步：`src/types/api.ts` 增加 `AdvisorHistoryEntry` 与 `history?:`，`src/pages/Advisor.tsx` 增加 `restoredMessages()`，409 恢复也走历史。

2. **恢复消费者页 footer 的“店员入口”**
   - 后端默认 `TAGSOUL_HANDOFF_ENABLED=1`；政策/人工请求进入 `waiting_human`，店员在 `/staff` 回复。
   - `src/components/Layout.tsx` 已恢复该 `<li>`，`dist` 同步恢复。
   - `/staff` 是公开店员入口，仍用 staff token 鉴权。

## 重新构建

如果 B 重新构建：

```bash
npm install
npm run build
```

源码补丁会保留；构建后把 `dist/index.html` 的脚本查询串改成新的版本号即可。若用 B 的原始源码重建，需要把上面两处补丁再合一次。

后端要求：0.5.4，`GET /api/advisor/session/:id` 返回 `history`，默认允许转接；不要求外部模型 API。
