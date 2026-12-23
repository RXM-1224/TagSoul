# 前端源码说明（给 A）

这个包同时包含 **源码** 和 **预构建产物**，你可以直接跑，也可以自己改。

## 最快运行（不需要 npm install）

```bash
cd 解压出来的目录
node check-backend.mjs     # 或 python3 check_backend.py
node serve.mjs             # 或 python3 serve.py
```

打开 `http://127.0.0.1:4173`。  
后端默认 `http://127.0.0.1:8000`，不在 8000 时：

```bash
TAGSOUL_BACKEND=http://127.0.0.1:8001 node serve.mjs
```

## 改页面 / 重新构建

需要 Node **18.17+**：

```bash
npm install
npm run dev -- --host 127.0.0.1 --port 5173   # 开发模式
# 或
npm run build                                 # 重新生成 dist/
node serve.mjs                                # 用新 dist 预览
```

`npm install` 需要网络；如果 Mac 上装不了依赖，就只改源码后把 diff 发回 B，由 B 构建。

## 源码位置

| 文件 | 内容 |
| --- | --- |
| `src/pages/Home.tsx` | 首页、小鬼气泡 |
| `src/pages/Catalog.tsx` | 目录、筛选栏 |
| `src/pages/Advisor.tsx` | 顾问对话、图片开关、加入方案 |
| `src/pages/Staff.tsx` | 店员页、验收信息 |
| `src/pages/Checkout.tsx` | 演示结算 |
| `src/api/client.ts` | 接口、options 归一化、readyz |
| `src/lib/advisor.ts` | 字符串/对象 options 兼容 |
| `src/index.css` | 字体、颜色、气泡样式 |

## 几个约束

- 后端契约按 **0.5.4** 测试；预检会拦住 0.5.2/0.4.0。
- 作品图不打包，全部走后端 `/images`；`public/images` 已从源码包排除。
- 店员口令由后端 `TAGSOUL_STAFF_TOKEN` 决定，页面不再硬编码开发口令。
- 如果你改了源码，请把改动文件或 diff 发回 B 合并，避免你那份 `dist` 和 B 的分叉。
- `dist/` 是预构建产物；改完源码要 `npm run build` 才会更新。
