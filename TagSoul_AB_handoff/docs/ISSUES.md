# 实施中遇到的问题与处理记录

记录时间：2026-12-09。环境：Mac 开发机 + `gzd`（10.22.114.9，2×RTX 5090，Ubuntu，Python 3.12.3）。

## 一、GPU 与部署环境

### 1. 5090 初始状态：无人使用
- 现象：两张 5090 均为 0 MiB 显存、0% 利用率、P8 待机，`nvidia-smi` 无计算进程。
- 结论：开始时没有其他人在用；后续是本项目启动的 Ollama/`llama-server` 占用。

### 2. gzd 无 sudo、无 pip、无 python3-venv
- 现象：`sudo -n true` 要密码；`python3 -m pip` 不存在；`python3 -m venv .venv` 报 `ensurepip is not available`。
- 处理：不申请 sudo，安装用户级 `uv 0.13.13` 到 `~/.local/bin/uv`，用 `uv venv --python 3.12 .venv` 建虚拟环境，`uv pip install` 安装依赖。
- 结果：gzd 上 FastAPI/uvicorn/pytest 均可运行。

### 3. Ollama 官方下载链接已变更
- 现象：旧地址下载到的 `ollama-linux-amd64.tgz` 只有 9 字节，内容为 `Not Found`。
- 原因：Ollama 改发 GitHub Release 的 `.tar.zst` 资产。
- 处理：改用 `v0.40.21` 的 `ollama-linux-amd64.tar.zst`（1,678,084,821 字节），用系统 `zstd` 解压到 `~/opt/ollama`。
- 结果：`ollama --version` 为 0.40.21。

### 4. `pgrep -f` 匹配到 ssh 命令自身
- 现象：启动脚本判断“Ollama 已在运行”，实际未启动，`curl` 返回 exit 7（connection refused）。
- 原因：`pgrep -f "ollama serve"` 会匹配执行该命令的 `bash -c` 命令行。
- 处理：改用 `pgrep -x ollama` 判断进程名。

### 5. `pkill` 与启动写在同一 ssh 命令导致 ssh 255
- 现象：重启服务时 ssh 退出码 255，新进程没起来。
- 原因：`pkill -f "[u]vicorn tagsoul_advisor"` 所在 bash 命令行后半段就包含 `uvicorn tagsoul_advisor`，`pkill` 把当前 shell 一起杀掉。
- 处理：停止与启动拆成两条 ssh 命令；停止命令用 `[u]vicorn` 写法避免匹配自身。
- 结果：可稳定重启。

## 二、真实模型抽取

### 6. 结构化输出漏掉整个 `set_fields`
- 现象：h2-01 首次真实请求返回 `status=clarify, code=need_preference`，profile 全空；直接调 `/api/chat` 看到模型只输出 `scene_hint`、`wants_explore`，没有 `set_fields`。
- 原因：JSON Schema 里 `set_fields` 不是 required，Pydantic 默认值又让校验通过，形成“合法但无用”的抽取。
- 处理：`extraction_schema()` 把顶层 `set_fields/clear_fields/wants_explore/need_clarification` 设为 required；系统提示明确“没有偏好也必须写 `set_fields: {}`，不得省略”。

### 7. 4B 模型字段抽取不稳定
- 现象：修好 required 后，`categories` 仍偶尔漏，预算也时有时无。
- 原因：`qwen3-vl:4b-instruct` 是 4B 小模型，指令遵循有波动。
- 处理：增加确定性 `rule_extract()` 兜底：预算（元/块/预算N）、宽度（“宽20厘米/不到20厘米宽”）、品类（耳钉/耳饰/耳环→earring、项链、戒指、挂画/版画）、排除佩戴（“不要耳针”）、风格/颜色/材质/形状。LLM 与规则合并，预算和宽度以规则为准。
- 结果：H2 与回归用例稳定通过；规则抽不到时仍由模型补。

### 8. “摆件”被错误映射成单一品类
- 现象：reg-03“房间摆件，预算180，宽20以内”只返回 a07-r19，漏掉 a05-r12（vessel）。
- 原因：规则把“摆件”映射为 `ornament`，`categories` 过滤把 vessel 排除。
- 处理：`摆件/水瓶/花瓶/器皿` 不再映射单一品类，交给 `scene=room` + 预算 + 宽度筛选；保留耳饰/项链/戒指/挂画映射。
- 结果：a05-r12（128元、宽7cm）与 a07-r19（32元、宽10cm）同时返回。

## 三、业务逻辑与接口

### 9. `Catalog.product()` 返回 `None`，service 按 `KeyError` 处理
- 现象：选入或组装卡片时可能 `TypeError: 'NoneType' object is not subscriptable`。
- 原因：C 模块的 `product()/artist()` 查不到返回 `None`，不是抛异常。
- 处理：service 所有取商品/作者的位置统一判空，缺失时跳过或按未知处理。

### 10. 商品图片字段名不一致
- 现象：卡片 `image_url` 为空。
- 原因：service 读 `image_path`，目录 JSON 字段实际是 `image_url`（已含 `/images/...`）。
- 处理：`_card` 兼容 `image_url`/`image_path`，优先目录值。

### 11. 切换场景后保存了旧 mode
- 现象：`switch_mode` 到 room 后，会话记录的 mode 仍是 outfit。
- 原因：`_finalize` 用了 `_resolve_session` 返回的旧 mode。
- 处理：以响应里的 `response["mode"]` 为准保存。

### 12. 店员回复接口二次序列化
- 现象：`POST /api/advisor/handoffs/{id}/reply` 500，`KeyError: group_name`。
- 原因：`staff_reply()` 已返回 dict，app 又调 `handoff_to_dict()`。
- 处理：直接返回 dict。

### 13. 恰好 2 件商品时探索卡丢失
- 现象：只有两件候选时，探索分支返回 1 件推荐、没有探索卡。
- 原因：`matches=products[:2]` 把两件都当推荐，候选为空。
- 处理：2 件时 `matches=1`、候选=第 2 件；≥3 件时 `matches=2`、候选=后段；无候选则保留 2 件推荐。

### 14. 所有推荐都记入 `seen`，探索位永远不可达
- 现象：首轮推荐后，再点“换一批/探索”永远没有探索卡。
- 原因：把本轮所有 `items` 都写进 `state[mode]["seen"]`，候选全被过滤。
- 处理：只有 `kind=explore` 的卡片写入 `seen`；推荐过的商品仍可作为探索候选。

### 15. `action=explore` 被要求必须带 message
- 现象：无 message 的探索按钮请求返回 422 `action=explore requires a non-empty message`。
- 处理：`TurnPayload` 只要求 `action=message` 非空；`explore` 可复用已有 profile。同时 explore 动作不再调用 LLM 抽取，只跑规则抽取，降低延迟。

### 16. 转接时商品卡丢失
- 现象：h2-04/h2-08 转接店员时 `items=[]`，店员看不到用户正在问的商品；显式“找店员确认某商品”还会走模型抽取后 clarify，商品上下文完全丢失。
- 处理：在售商品即使转接也保留商品卡；显式人工诉求且消息里带商品名/ID 时，直接走 `_answer_product_question`（`product is not None and (aspects or topics or EXPLICIT_HUMAN_RE)`）。

## 四、测试脚本自身

### 17. live runner 的三个 bug
- `time.isoformat()` 不存在 → 改 `datetime.now().isoformat()`。
- `target_turn` 是 1-based，直接索引越界 → `turns[target-1]`。
- `--suite h2` 按 `suite == "h2"` 过滤，实际字段值是 `paired` → 改为“非 regression”。
- 幂等响应头是 `true/false`，探针按 `1` 判断 → 兼容两者。

### 18. 房间场景剩余预算为 `None`
- 现象：reg-03 切到 room 后 `remaining_budget_fen=null`。
- 结论：这是预期行为。两个场景各自保存 profile，房间没有设置预算，所以剩余预算为空；切回 outfit 后 120 元预算和已选状态都保留。

## 五、步骤 3–6 新增问题

### 19. 旧库缺 `app_version` 列，日志异常被静默吞掉
- 现象：步骤 3 的 human_only 用例日志查不到；`GET /api/advisor/logs?session_id=...` 返回空。
- 原因：`turn_logs` 新增 `app_version` 后，旧 SQLite 没有该列；`_log_turn` 的 `except Exception: pass` 把 `no such column` 吞掉，表面 200、实际 0 条。
- 处理：`_migrate()` 对 `turn_logs` 做 additive `ALTER TABLE`；`_log_turn` 改为 `logger.exception(...)`，日志写失败不再静默。
- 结果：human_only 日志可查，且 `model_version=null`，证明未调用模型。

### 20. `TAGSOUL_IMAGE_SUPPORT=true` 不生效
- 现象：重启后 `/capabilities` 仍是 `image_support=false`。
- 原因：`Settings.from_env()` 只把字符串 `"1"` 当开启。
- 处理：启动命令统一用 `TAGSOUL_IMAGE_SUPPORT=1`；文档注明只认 `1`。

### 21. 模型把“第二件的形状”写进 `shapes`
- 现象：真实请求“第二件的形状我喜欢”后 `profile.shapes=["第二件的形状","花形"]`。
- 原因：4B 模型把指代词当成偏好值输出；后端合并时未清洗。
- 处理：`_norm_list` 丢弃“第X件/这个/那个/它/该作品/这件/那件”等指代短语；序号对应的实际商品字段由后端补入。
- 结果：`shapes=["花形"]`，预算/品类保留。

### 22. free_ai 事实措辞触发 runner 误报
- 现象：free_ai 的 h2-02/04/07 返回“有现货/有货”“7.0厘米”，facts 检查只认“在售”“7cm”。
- 原因：自由组由模型措辞，词面与固定组不同。
- 处理：事实检查接受等价说法（在售/有货/有现货；7cm/7厘米/7.0厘米），不修改业务回答。
- 结果：free_ai 12/12、constrained 12/12。

### 23. `first_effective_reply_ms` 语义错误
- 现象：员工回复后 handoff 的 `first_effective_at` 等于 `answered_at`，日志耗时 0，顾客还没读到。
- 原因：把“员工回复时间”当成“顾客可见时间”。
- 处理：员工回复只写 `answered_at/human_handling_ms`；`GET /api/advisor/session/{id}` 首次读到 answered 时调用 `mark_first_effective()`，回填日志的 `first_effective_reply_ms`，并把该条日志改为 `status=ok/reply_by=human/final_reply=店员消息`。耗时至少 1ms。
- 结果：步骤 4 样本中顾客读取后才出现首次有效回复耗时。

### 24. `setsid` 启动仍让 ssh 挂住
- 现象：`setsid ... & disown` 的 ssh 命令 60 秒不返回，被移到后台 job。
- 原因：ssh 等待子进程/会话退出。
- 处理：改用 `setsid -f`（fork 后父进程立即退出），并把停止/启动拆成两条 ssh。

### 25. 步骤 4 报告把回归也算进“16 条”
- 现象：报告标题“16 条”但表里 24 行。
- 原因：8 条 H2 × 2 组 = 16，加 4 条回归 × 2 组 = 8。
- 处理：报告拆成 H2 与回归两张表；60 件版改为按记录动态计算（18 条 H2 + 8 条回归）。
- 结果：30 个旧数字不再硬编码，后续换用例不会错位。

## 六、当前仍存在的限制
- 图片输入默认关闭（`TAGSOUL_IMAGE_SUPPORT=false`），multipart 可接收但忽略；开启后会把 base64 传给 Ollama。
- 服务目前是单 uvicorn worker；并发正确性依赖进程内锁，横向扩容需要改成跨进程锁/队列。
- 店员 token 是开发默认值，上线前必须换。
- 真模型只验证了 `qwen3-vl:4b-instruct`；`qwen3:1.7b` 已拉取但未做完整回归。
- 解释文案由 4B 模型生成，事实由目录/规则约束，但表达质量仍可能有波动。
- BGE 只提供 `HybridRanker` 接口与缺索引回退，未建真实向量索引、未训练小排序器。
- 图片线索依赖 4B 多模态判断，可能漏颜色/材质；因此必须顾客确认后才写入偏好。
- B 的真实页面与 C 的整站结算不在本工作区，端到端浏览器联调与下单尚未完成。
- H2 人工组未纳入 18 条 AI 对比；纯人工零模型由步骤 3 的 `human-only-model-zero` 单独验证。
- 首轮场景识别仍可能被模型误判；当前策略是“明确词优先、模型 hint 次之、都不明确先问”，并保留用户显式 `mode` 最高优先级。
- B/C 真实页面未接入，整站验收与真人 H2 基线仍未完成；桌面工作流见 `~/Desktop/TagSoul_A_整站验收与补齐工作流.md`。
- 旧 12 件 `data/`、旧目录 DB 与旧证据已按用户要求删除；若需回退，只能从团队版本库/原始交接包恢复，不能在当前机器上直接切换。

### 26. 首轮场景只认关键词，模型 `scene_hint` 被忽略
- 现象：首轮“想给餐边一角添点色彩，180 元以内”即使模型返回 `scene_hint=room`，仍按 outfit 推荐耳钉。
- 原因：`_dispatch` 只用 `ROOM_INTENT_RE` 切场景；模型抽取发生在 `_message` 内，抽取结果从未参与首轮场景判断。
- 处理：首轮未显式传 `mode` 时按“明确穿搭词 → 明确房间词 → 模型 `scene_hint`”判定；模型也为空但已有预算/风格等偏好时，返回 `clarify/scene_clarification`，先问“给自己找配饰还是给房间找作品”；`scene_hint` 的 schema 描述与提示词明确要求“不确定写 null”。
- 结果：用户原句复测 `mode=room`、预算 18000、推荐 `a05-r12`；“预算180元，自然一点”先问场景，答“房间”后切 room。

### 27. 澄清场景后下一轮无法用关键词切场景
- 现象：首轮返回 `scene_clarification` 后 `step=clarify`，下一轮说“房间”时 `_dispatch` 仍要求 `step=="new"`，不会切 room。
- 处理：首轮关键词切场景允许 `step in ("new","clarify")`，且仍要求场景无已选/偏好。
- 结果：新增回归 `test_step3_first_message_asks_scene_when_model_and_text_are_unsure` 覆盖“先问场景→答房间→mode=room”。

### 28. 探索测试依赖“无场景首轮”
- 现象：`test_step2_explore_card_is_limited_and_differs` 的首轮只有预算/颜色，新增场景澄清后不再直接推荐。
- 原因：旧测试恰好利用了“没有场景判断”的宽松行为。
- 处理：测试显式让 FakeModel 返回 `scene_hint=outfit`，保留探索卡断言；另加 3 条首轮场景回归。
- 结果：首轮场景回归加入后本机 41 passed；60 件目录接入后最终 46 passed。


### 29. 换 60 件数据后旧测试假设失效
- 现象：预算 200 元银色耳钉从 2 件变 4 件；`A03-r9` 不再总是第二件；房间“摆件/水瓶”会同时命中 ornament/vessel；旧测试断言精确列表和 `a03-r9`。
- 原因：新目录把耳饰扩到 12 件、摆件/器皿/版画混排，排序按同分 ID 升序，旧 12 件快照的固定顺序不再成立。
- 处理：测试改为“包含/首位/允许集合”断言；`run_step2` 初始与预算断言放宽；`run_concurrency` 用该访客自己的 `items[1]` 验证隔离；房间测试显式接受 a05-r12+a07-r19。
- 结果：46 passed；26/26 live；探针 0 failures。测试仍然锁业务约束（预算、品类、售罄、宽度），没有为了通过而放宽硬条件。

### 30. 无价商品在目录 API/导入/助手链路中的空值
- 现象：新数据 `a01-r16` 可售但 `price_fen` 为空；旧目录导入器拒绝非整数价格，助手 `_card`/`int(None)` 会崩，自由回答把空值读成“不限”。
- 原因：availability 与 price 是两个独立事实；旧代码用“价格必须为正整数”隐式承担了“可购买”语义。
- 处理：`tagsoul_catalog.catalog.import_catalog` 允许 available 且价格为 None（与现有解析一致）；`eligible_products` 继续要求有效价格；`_card`/`_product_facts` 保留 None 并带 `price_note`；select 抛 409 `price_unavailable`；事实回答说“售价在目录中未记录”。
- 结果：目录 59 available + 1 sold_out；h2-09 不编造价格并能转人工；买不到的未标价作品不会进入方案。

### 31. “留一件”没触发留货转接
- 现象：h2-09 constrained“今天还有货的话，能先帮我留一件吗”返回 ok，未进人工队列。
- 原因：`discount_hold` 只匹配“留货/预留/留住”，不匹配“留一件”；商品问答路径只看价格/库存方面。
- 处理：正则补 `留(?:一件|一个|一|个|着|起来)`；`_answer_product_question` 先检测政策话题，命中即转人工并保留商品卡。
- 结果：constrained h2-09 waiting_human + handoff_id；free_ai h2-09 只陈述“有货、售价未记录”，不承诺留货。

### 32. 自由回答把空价格说成“标注为不限”
- 现象：free_ai h2-09 回答“价格标注为‘不限’”，会误导顾客。
- 原因：`_product_facts` 用 `yuan(None)` 得到“不限”字符串；模型照抄。
- 处理：`price_yuan` 对 None 输出 null，并加 `price_note="目录未记录售价"`；free prompt 的事实区不再出现“不限”。
- 结果：真实 free_ai 回答改为“价格未记录/无法提供具体金额”，runner 校验通过。

### 33. 前端店员页提示的默认口令与实际部署不一致
- 现象：`/staff` 提示“开发期口令 `tagsoul-dev-staff`”，但本机 `runtime.json` 设置的是自定义 `TAGSOUL_STAFF_TOKEN`；按提示输入会得到 `a valid staff token is required`。
- 原因：B 的构建包按开发默认值写死提示；A 的 LaunchAgent 为了不暴露默认口令，换成了部署自定义值。两边没有在联调时对齐。
- 处理：不把真实 token 写进前端或交付文档；在联调文档和交付报告里明确“从 `runtime.json` 取当前值”。如果要做公开演示，应另起一个只用于演示的实例并显式设回默认口令，演示完再换掉。
- 结果：用 runtime.json 当前值登录成功，店员队列、回复和 RUNTIME 验收信息都正常。

### 34. 刷新顾问页后不重铺逐轮历史
- 现象：整页刷新 `/advisor` 后只剩最新一条店员回复和商品卡，用户句、前一轮模型解释都不见了。
- 原因：`GET /api/advisor/session` 返回的是当前会话快照 `reply`+`items`，不是消息数组；B 的前端按快照渲染，没有本地补历史。
- 处理：`turn_logs` 新增 `user_message`、`mode` 并自动迁移；`snapshot` 从 turn 日志生成 `history`（user/advisor/staff，advisor 卡片由 `displayed_product_ids` 重建）。B 的本地 dist 会话恢复分支改为优先渲染 `t.history`，并加缓存键 `?v=history2`。
- 结果：补丁上线后的新会话，刷新可看到用户句、每轮回复与商品卡；旧会话只有 `user_message` 为空之前的日志，无法补出用户句。B 重新构建会覆盖本地 dist 补丁，需要重新应用。

### 35. 店员入口开关反复：先关闭、后确认可接通
- 现象：用户先要求“不要转店员了”，随后确认“店员入口可以接通了”，并要求恢复默认转接 + 入口。
- 处理：`Settings.handoff_enabled` 默认恢复为 `True`，`TAGSOUL_HANDOFF_ENABLED` 默认 `1`；`_handoff_response` 和 `_answer_product_question` 重新创建 handoff，消费者页 footer 恢复“店员入口”。需要关闭时设 `0`，回到 `policy_unconfirmed`。
- 结果：真实接口问“这个能打八折并留货吗”返回 `waiting_human` + `handoff_id`；店员页回复后 `GET session` 为 `answered`，history 为 `user/advisor/user/advisor/staff`；88 tests passed。

### 36. 店员回复后刷新，转接说明消失、店员回复出现两遍
- 现象：政策问题转接后，刷新 `/advisor` 只看到一条“店员回复”，上面的“已为你转接”不见了；DOM 里实际有两条相同店员文本。
- 原因：`store.mark_first_effective()` 为了记录“最终可见回复”，把对应 `turn_logs.final_reply` 覆盖成 `staff_message`；`snapshot` 又用 `final_reply` 重建 advisor 历史，于是 advisor 条目变成店员文本，随后再追加一条 staff 条目。
- 处理：`service.snapshot` 构造 history 时，如果该 turn 的 `human_intercepted` 且带 `handoff_id`，advisor 文本固定为“这项请求需要店员确认，已为你转接。”，不再复用被覆盖的 `final_reply`；同时加回归断言。
- 结果：刷新后 history 为 `user / advisor(已转接) / staff(店员回复)`，店员文本只出现一次；`pytest -q` 88 passed。

### 37. “还有《骨结坠》类似的作品吗”返回无关作者作品
- 现象：用户点名某件作品并问“类似的作品”时，若上一轮预算/品类限制较窄，助手回复“按当前全部限制暂时没有完全吻合的款式”，却给出了《骨结坠》本身和其他作者的《草莓项链》《苹果核耳钉》。
- 原因：商品标题识别只覆盖价格/材质/尺寸等事实问题；“类似/其他作品”没有 aspect/topic，落入模型抽取+严格过滤；无匹配时 `_related_fallback_items` 只做跨作者多样化放宽，既不绑定被提及作品的作者，也不排除原作品。
- 处理：`service.py` 新增 `SIMILAR_WORK_RE` 与 `_same_artist_turn`；在 `_message` 的 human_only 分支之后优先处理“单件已识别商品 + 类似/同作者/其他作品”诉求，直接取同 `artist_id` 的其他在售且未选作品（最多 3 件，按品类/风格/材质/颜色相似度排序），回复与卡片理由均使用目录事实，不继承上一轮的窄预算/品类过滤；预算不足只做提示。无其他在售作品时返回 `clarify/no_same_artist`，不转店员。
- 结果：`还有骨结坠类似的作品吗` 返回 `a12-r20 霜晶花环`（380 元，野生她），不含 `a12-r10` 或其他作者；`a12-r20` 已选为空；带上一轮 120 元预算的真实会话同样返回 `a12-r20` 并提示高于当前剩余预算。新增回归测试；`pytest -q` 96 passed。
