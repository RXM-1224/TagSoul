# TagSoul C 模块联调说明

本包有 60 件商品、12 位作者的目录和图片，SQLite 导入、FastAPI 目录接口、规则筛选排序及回归测试。目录版本 `tagsoul-handoff-60-v5`。导入使用单独的目录数据库，A 可以继续维护自己的会话数据库。

## A 顾问服务（0.5.4）

`tagsoul_advisor/` 已实现单轮推荐、多轮会话（选择/移除/切场景/探索/幂等）、自然语言首条房间意图、自然语言“第二件”、三组固定、店员队列与案例级日志，并接入 Ollama `qwen3-vl:4b-instruct`。当前目录为 60 件/12 作者。0.5.1 合入了商品多字段问答、比价、同名澄清和多轮转接；**当前默认开启店员转接**（`TAGSOUL_HANDOFF_ENABLED=1`），消费者页 footer 有“店员入口”，需要关闭时设 `0` 并重启。部署、启动、测试结果见 [DELIVERY_REPORT.md](DELIVERY_REPORT.md)；B/C 接口契约见 [docs/B_C_HANDOFF.md](docs/B_C_HANDOFF.md)；问题清单见 [docs/ISSUES.md](docs/ISSUES.md)。

```bash
cd ~/tagsoul_ab
.venv/bin/uvicorn tagsoul_advisor.app:app --host 0.0.0.0 --port 8000
```

## 前端局域网访问

前端的 `serve.mjs` 默认只绑 `127.0.0.1:4173`。要让手机或另一台电脑打开，用同级目录的 `tagsoul-web-frontend B/start-lan.sh`：

```bash
cd "/Users/rxm/Desktop/gzs Term 1/NLP/TagSoul  FP/project/tagsoul-web-frontend B"
./start-lan.sh
```

当前 Mac 地址是 `10.31.76.156`，顾问页为 <http://10.31.76.156:4173/advisor>。`/api` 和图片由前端代理到本机 `8000`，不要改 `VITE_API_BASE`。IP、防火墙和安全边界见 [docs/LAN_ACCESS.md](docs/LAN_ACCESS.md)。

## 启动

在解压后的根目录执行。Python 3.10 或更新版本。

```powershell
python -m pip install -r requirements.txt
python -m tagsoul_catalog import
python -m tagsoul_catalog serve
```

默认导入 data，生成 catalog.sqlite，目录演示服务监听 127.0.0.1:8000。可通过 --data、--db、--port 改路径和端口。使用 `python -m pip install httpx` 安装 HTTP 测试依赖，再运行 `python -m unittest discover -s tests -v`。

## 给 A 的调用方式

把 tagsoul_catalog 模块放进项目，导入数据后创建 Catalog 实例。A 负责把会话 profile 转成这里的 Profile。顾问请求的 mode 填入 scene，预算统一使用人民币分，尺寸使用厘米。仅传已从会话确认的字段。本模块对未知字段报校验错误，避免硬约束静默丢失。

```python
from pathlib import Path
from tagsoul_catalog import Catalog, Profile, eligible_products, rank_products

catalog = Catalog(Path("catalog.sqlite"))
profile = Profile(scene="outfit", budget_max_fen=12000,
                  categories=["earring"], styles=["自然风"])
eligible = eligible_products(profile, catalog)
ranked = rank_products(profile, eligible)
# 用排名中的 product_id 对应 eligible 里的原始作品记录。
```

Profile 支持 scene、budget_max_fen、categories、excluded_categories、excluded_wearing_types、required_wearing_types、excluded_materials、max_width_cm、max_dimensions_cm，以及 required_colors、styles、colors、materials、shapes、finishes。required_colors 用于明确要求的目录颜色，colors 用于排序偏好。尺寸字段按商品数据中的命名维度精确比较。对耳饰施加佩戴排除项时，未知佩戴结构也会被过滤。rank_products 返回 product_id、score、matched_features。同分按 ID 升序。

排序是可替换函数。默认采用风格 3、场景 2、颜色／材质／形态各 1，表面质感附加权重 1，按有明确偏好的权重归一。两个 H2 AI 组使用同一目录、过滤器和排序器。A 可在选入方案时用剩余预算和最新目录再次调用过滤。

同一 FastAPI 应用中用 `app.include_router(create_router(catalog))` 接入。router 从 tagsoul_catalog.api 导入。图片由部署端将 data/images 挂载到 /images。目录版本用 `catalog.version()` 获取。

## 给 B 的接口

| 路径 | 返回 |
|---|---|
| GET /api/products | 商品数组，可用 scene、category、availability、artist_id 筛选。 |
| GET /api/products/{id} | 商品详情，包含 price_fen、image_url、availability、care_instructions。 |
| GET /api/artists | 作者数组。 |
| GET /api/artists/{id} | 作者详情及其 product_ids。 |
| GET /images/{filename} | 目录图片。 |

未知详情 ID 返回 404，非法 scene 或 availability 参数返回 422，无匹配列表返回空数组。真实生效的价格、库存和保养文案由目录响应提供。data/examples 中的顾问 JSON 是联调样例，正式聊天和店员接口由 A 接入，部署用同源地址。

## 数据与验证范围

目录采用 60 件/12 作者的联调快照，补值与来源在 data/integration_notes.csv，字段来源在 data/attribute_sources.csv。售价为空与目录可售可以同时存在；购买候选仍要求有效售价。坏批次在写入前验证，SQLite 写入单事务。测试覆盖导入和重复导入、坏数据保留旧目录、预算边界、售罄、未知佩戴与尺寸、排序解释、商品和作者接口、静态图及响应样例一致性。

这批测试验证 C 模块的实际行为。接入 A 的真实 Agent 后，再用固定脚本验证多轮、两种 H2 策略和人工转接。


## 排序与运行验收

现有服务默认 `TAGSOUL_RANKER=rules`。下列命令在项目根目录、团队已配置的 Python 和 Ollama 环境执行。若 Ollama 在另一台机器，先设置 `TAGSOUL_OLLAMA_URL`。

```bash
ollama pull bge-m3
.venv/bin/python -m tools.build_bge_index
.venv/bin/python -m tools.train_synthetic_ranker --with-bge
```

- **BGE 预览**　启动前设置 `TAGSOUL_RANKER=bge`。项目自带 v5 的 60 件作品索引，编码器 digest 与团队 5090 生成时一致方可使用。目录、商品文本或编码器变更后重新生成。可用 `TAGSOUL_BGE_INDEX`、`TAGSOUL_BGE_MODEL`、`TAGSOUL_EMBED_TIMEOUT` 配置。先做硬过滤，再按 0.7 语义分与 0.3 规则分排序，超时或索引不匹配时回到规则。
- **合成排序测试**　启动隔离实例时设置 `TAGSOUL_RANKER=learned_synthetic`。默认读取 `evaluation/artifacts/ranker_logreg_synthetic.json`，也可设置 `TAGSOUL_LEARNED_MODEL`。训练标签由独立权重规则生成，标记为 `rule_synthetic`。正式真人标注表留给实际试用。当前小模型使用目录和标签特征。BGE 混合版作为单独的对照使用。
- **检查实际排序**　`/api/advisor/capabilities` 报告配置和启动时排序就绪状态。逐轮日志的 `ranker_version`、`ranker_fallback_reason` 报告每次实际分支。没有经过排序的回合保留空值。两组 H2 AI 固定同一配置，复核回放中是否回退。
- **启动与恢复**　`/healthz` 表示 HTTP 在运行，`/readyz` 检查目录版本、会话库可读和 Ollama 中的对话模型。用 `python -m tools.backup_databases <新目录>` 生成两个一致的 SQLite 快照。恢复时用新实例的 `TAGSOUL_CATALOG_DB`、`TAGSOUL_SESSION_DB` 指向快照副本，同时配置匹配的 `TAGSOUL_DATA_DIR`，检查目录和原访客会话后再切换入口。
- **部署**　可用 `deploy/tagsoul-advisor.service` 作 Linux 用户级 systemd 模板，按机器上的实际路径调整，准备权限为 600 的 `.env.advisor` 后启用。该模板监督顾问进程，Ollama 由主机既有方式管理。展台保留单 worker。通过 HTTPS 代理时设置 `TAGSOUL_COOKIE_SECURE=1`、独立随机的 `TAGSOUL_STAFF_TOKEN` 与 `TAGSOUL_TEST_TOKEN`、实际 `TAGSOUL_CORS_ORIGINS`。避免向浏览器下发店员或测试 token。部署启动和实际访问仍由展台环境验收。
- **并发与店员记录**　`TAGSOUL_MODEL_CONCURRENCY` 默认 2，限制进程内同时执行的顾问回合，满载返回可重试的 `503 advisor_busy`。店员回复可以附 `staff_alias`，作为共享凭据下的自填审计备注。无此字段的既有客户端可继续提交。

本次复跑见 [复测记录](DELIVERY_REPORT.md#9-a-050-改进与复测)。


## H2 30 题复跑

[H2 题库与评测说明](evaluation/h2_30/README.md)保留原 30 题和人工基线。[0.5.1 合并版回放](evaluation/h2_30/merged_0_5_1_rules/README.md)记录同一批题在真实 5090 上的两个 AI 组结果、逐案复核和工单。

在同一隔离实例固定模型、目录、策略和排序器。新回放使用新的输出目录。

```bash
python evaluation/h2_30/evaluate.py --project .
python evaluation/h2_30/evaluate.py --project . --base http://127.0.0.1:8000 --output evaluation/h2_30/new_replay
```
