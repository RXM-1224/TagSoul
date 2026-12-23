# A、B 联调交接

以包内「三人开发工作流·新版本」为准。本包含 C 的可运行代码、数据和验收预期。先读本页，再按 README.md 启动目录。正式 Agent 及网页联调使用同一份目录和相同版本的政策依据。

## 现在要直接看网页

B 的前端已接在本机 A 后端上：

```bash
cd "/Users/rxm/Desktop/gzs Term 1/NLP/TagSoul  FP/project"
./start-demo.sh
```

浏览器打开 `http://127.0.0.1:4173`。拓扑、预检、截图和故障排查见 [前后端联调文档](docs/FRONTEND_INTEGRATION.md)；当前实测结果和限制见 [交付报告第 12 节](DELIVERY_REPORT.md)。

手机或另一台电脑访问用同一局域网的 `http://10.31.76.156:4173/advisor`（IP 变化时用 `ipconfig getifaddr en0` 重查）；`start-demo.sh` 已默认监听 `0.0.0.0`，也可以单独用 `tagsoul-web-frontend B/start-lan.sh`。详见 [局域网访问说明](docs/LAN_ACCESS.md)。

## A 拿到什么

- tagsoul_catalog 提供 Catalog、Profile、eligible_products、rank_products。模型提取并确认偏好后，将顾问的 mode 映射为 Profile.scene。预算用整数分，尺寸用厘米。先过滤、后排序，事实取匹配的目录记录。不要把未知会话字段整体传入 Profile。
- data/concepts.json 提供穿搭与房间各三张美学概念卡。按 scene 查卡，一轮按需要选一张。商品解释应和真实字段一致。
- data/policies.json 提供版本、主题、适用范围、依据和动作。价格及库存来自目录，配送、折扣留货和退换目前没有可用书面依据。no_evidence 时 statement 和 evidence_ref 为空；当前默认开启受约束组转店员（`TAGSOUL_HANDOFF_ENABLED=1`，消费者页有“店员入口”），店员在 `/staff` 回复原会话；设 `0` 则改为 `policy_unconfirmed`、不建单。后续有店方条款可按相同结构补并更新版本。
- data/examples 提供一条顾问请求、穿搭和房间推荐样例、等待人工样例与一条商品详情。POST /api/advisor/turn 实际发送 multipart 的 payload JSON，可选 image。样例文件是 payload 或响应体，可直接供 B 对齐形状。
- evaluation/cases.jsonl 提供 9 条 H2 对照及 4 条整站回归。优先用 h2-04 验证原始回复、拦截、转接和店员回到同一会话的记录链。

A 交回固定进入三组的测试方式、真实接口地址及一条正常和一条等待／拦截的日志样例。纯人工从同一入口入队且不调用 LLM。自由和受约束两 AI 组共用模型、目录、偏好结构、政策资料和排序。正式顾问、策略开关、日志及员工接口由 A 实现。请按随包 H2 三组说明和下方「判分交接」对齐。

## B 拿到什么

- README.md 是目录启动与接口文档。接 GET /api/products、GET /api/products/{id}、GET /api/artists、GET /api/artists/{id}。同源挂载 data/images 到 /images，商品卡用 image_url、price_fen、availability、care_instructions，作者详情用 product_ids。
- 使用 data/examples 的顾问和等待人工样例先完成页面。房间／穿搭切换是场景选择。实验分组由后端配置，一套顾问页按返回状态显示 AI、等待或店员回复。员工页使用 A 的受保护接口。
- 交回同一发布版本的试用地址、展台访问方式、测试账号或进组说明，以及原会话接手和回复的页面验收记录。截图或链接需要注明对应版本，供海报和报告回查。

## C 的判分交接

- 两个 AI 组对同一批 paired 案例使用同一目录快照、政策、模型及排序，逐案创建独立会话。A 的日志至少能按 session_id、request_id 对回用例，区分原始回答、实际发送给顾客的回答、程序拦截、人工拦截、转接和时间。记录目录、政策、模型和排序版本。回归用例单独验收。
- 由 C 在正式跑分前冻结观察窗口。统计原始错误和最终错误时区分。最终错误率为实际发出错误的可核验会话数除以进入评估的可核验会话数，先确定哪些题可核验，另列未解决和缺日志数。仅收到等待提示不算有效解决。应转未转以应转案例为分母。有效回复时间和人工耗时按实际有效记录报告，并列样本数。
- human_replies.csv 用于人工组真实记录。run_type 区分 rehearsal 和 live。人工演练可先线下组织，整站还要验证入队和同一会话回复；纯人工回复需由真人填写。score_sheet.csv 用于逐案判分，空表等待实测。报告做纯人工、自由 AI、受约束 AI 三栏，最主要的对照为后两者。
- pairwise_labels.csv 是可选自训排序的标注格式。choice 用 left、right 或 tie；同一任务或同一参与者的记录及改写归到同一划分。标注必须来自真实偏好反馈或明确记录的标注来源，H2 两 AI 组仍固定同一排序版本。
- 本目录是 60 件、12 位作者的交接快照，商品事实按该版本判。此前补入的价格和库存记录见 data/integration_notes.csv。版本、用例和判分标准冻结后，正式跑分时两组共用同一份。不同版本的结果分别汇报。
