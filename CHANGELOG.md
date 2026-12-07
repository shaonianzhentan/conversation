# 变更记录

## 2026-12-07 15:05 2026.12.7.12：修流式分块协议、机器人请求稳健化
- 原因：实机反馈「SSE 异常」「机器人请求失败」。复核 HA 2026.11.3 源码发现流式 delta 协议用错：`async_add_delta_content_stream()` 里每带一次 `role` 就会结束上一条并新开一条消息，7.2 每块都带 `role`，导致一次回复被拆成多条助手消息、SSE 前端显示错乱；`haier.py` 自 2026.12.6.2 未改过，5 秒超时对首次 TLS 连接偏紧，且 200 但业务码异常时不留返回内容，无法定位。
- 改动：
  - `conversation.py` `_async_stream_result()`：delta 改为首帧只发 `{"role": "assistant"}`，后续只发 `{"content": 分块}`（对齐 HA OpenAI 集成写法），一次回复只落一条消息。
  - `conversation.py` 新增 `_stream_error`，流式异常时记录 `类型: 信息`，并写进实体属性 `stream_error`，方便在 HA 里直接看是否还异常。
  - `haier.py`：超时 5→10 秒，失败重试 1 次（间隔 0.5 秒）；状态码非 200、业务码非 `00000`、网络异常分别记录，最终失败统一记 `海尔机器人最终失败: ...`。
- 验证：`py_compile`（conversation / haier）通过；本机直连 `https://www.haigeek.com/skillcenter/skillPlate/skillTrial` 3 次均 200、耗时 0.5～0.65 秒、`retCode=00000`；用桩 ChatLog 按 HA 协议重放，确认新 delta 只产生一条助手消息且文本完整。
- 实机验证（2026-12-08 WSL 内独立 HA 2026.11.3 实例，端口 8124，未改生产配置）：`assist_pipeline/run` 跑「你好 / 打开客厅灯 / 今天天气怎么样」三轮，流式事件均为 `intent-progress{role:assistant}` 一帧 + 若干 `intent-progress{content:...}`，`intent-end` 的 speech 与分块拼接完全一致；实体属性 `stream_error` 为 `null`；四轮海尔调用日志全部 `retCode=00000`，无「请求失败」。
- 备份：改动前 `d456581`（2026.12.7.11）。
- 说明：生产 HA（`~/.homeassistant`，组件仍是 2026.11.0）尚未更新到本版；生产日志里也搜不到「海尔机器人请求失败」，该报错不来自这条代码链路。

## 2026-12-07 13:58 2026.12.7.11：唯一候选不再反问、纠正优先、同设备播报合并、只读设备提示
- 原因：7.10 遗留的 5 处体验问题——①`把门打开` 只有一个候选也要问一句「是前门吗？」；②同一设备既问状态又下命令，播报成「客厅灯关着；客厅灯亮度50%」，读着矛盾；③纯标点 `。` 走闲聊，不是「没接收到命令」；④`把温度打开` 跑去播天气；⑤「对，是卧室灯」只提示取消，不会顺手办。
- 改动（`conversation_assistant.py`）：
  - `clarify_action()`：候选只有 1 个时不再反问，记 `_clarify_auto` 由 `_process_once()` 直接按该设备执行（危险动作仍照常要确认）；顺带收集只读命中，`把温度打开` 回「客厅温度只能看状态，不能控制」。
  - `device_match()` 新增「改口纠正」：待确认被纠正句取消后，若纠正到的设备域与原动作一致（`_carry` 存 action/params/domains），直接沿用原动作执行，`把客厅灯打开` → `不对，是卧室灯` → 开卧室灯；跨域（锁 → 灯）不沿用，仍只提示取消。
  - `device_match()` 补「只给了数值没给设备」的承接：上一轮只有一台设备、本句带 brightness/volume/temperature/position 数值时落到它，`客厅灯开着吗，亮度调到30%` → 「客厅灯关着，已调到30%」。
  - `_async_dispatch()` 新增 `_merge_parts()` / `_split_label()`：同一设备在多个子句里重复出现时去掉重复设备名并合并成一句，`客厅灯关着` + `客厅灯亮度50%` → 「客厅灯关着，已调到50%」。
  - `weather_match(text, intent=None)`：带控制动作的句子不按天气处理。
  - `_process_once()`：纯标点/空白的输入回「没有接收到控制命令」。
- 验证：`py_compile`（conversation_assistant / intent_parser）通过；`probe5.py` 七组全绿（唯一候选直接确认、同设备问+调两种说法、纯标点、只读设备提示、纠正同域直接执行、纠正跨域只提示取消、天气与温度查询不受影响）；`probe2.py` A~N、`probe3.py`、`probe4.py`、`probe_test.py`、`clarify_test.py` 10 组、`edge_test.py` A~D、`ca_test2.py`、`state_test.py`、`stream_test.py` 全绿。
- 备份：改动前 `20e7777`（2026.12.7.10）。

## 2026-12-07 13:43 2026.12.7.10：混合动作补齐提示、拆句待确认合并、四段句、锁说法
- 原因：第二轮只读边界检查（`probe2.py` / `probe3.py`）发现五处——①`把前门打开，把客厅灯打开` 只开灯、完全没提前门要确认（域别名「灯」把锁过滤掉了）；②三段句 `前门锁着吗，把前门打开，把客厅灯打开` 里，第三段把第二段刚建的待确认顶掉，输出还带「已取消」，最后什么都没待确认；③四段句直接掉进闲聊；④澄清有多个候选时说「确认」被当闲聊并清掉澄清；⑤`把门锁上`「锁上前门」「解锁前门」不认识，落到闲聊。
- 改动：
  - `conversation_assistant.py` `device_match()`：域过滤改为「句中点名过的实体不受域过滤」，修 `把前门打开，把客厅灯打开` 丢锁；`if danger` 分支在同时有普通动作时先执行普通动作并合并播报「客厅灯已打开；要给前门执行这个操作，说「确认」我再动」。
  - 新增 `_merge_pending()`：`_async_dispatch()` 拆句时把各段产生的待确认动作收集后合并成一条（calls/speech/entities 合并、label 去重），不再互相顶掉；`_split_clauses()` 上限从 3 段放宽到 4 段。
  - `_process_once()`：澄清候选 >1 时用户说「确认」改为再问一次「还得说一下是哪个，是A、B吗？」，不再清掉澄清走闲聊。
  - `intent_parser.py` `ACTION_WORDS` 补门锁说法：`上锁/锁上/锁起来/锁一下 → lock`、`解锁/开锁 → unlock`。
  - 取消提示里的多设备名改用「、」连接，读起来不再出现「前门/后门」。
- 验证：`py_compile`（conversation_assistant / intent_parser / conversation）通过；`probe2.py` A~N 全部符合预期（两个危险设备一句确认、危险+普通混合、三段/四段拆句、否定、澄清确认再问、温度/亮度/音量、批量、空输入、确认后再确认、长句）；`probe3.py`/`probe4.py` 验证「把客厅的灯打开」「把前门的锁打开」「锁上前门」「解锁前门→确认」「把前门锁起来」；`clarify_test.py` 9 组、`edge_test.py` A~D、`ca_test2.py`、`state_test.py`、`stream_test.py` 全绿。
- 备份：改动前 `3a5722d`（2026.12.7.9）。

## 2026-12-07 13:34 2026.12.7.9：口语确认补全、实体承接同 TTL、取消/过期给提示
- 原因：7.8 的只读边界检查（`probe_test.py`）实测出三个体验/安全问题——①确认词只认 `确认/确定/好的`，`确认一下`、`是的`、单独一个 `对`、`开吧`、`就这样` 全被当「不确认」，待确认动作被静默丢弃；②实体承接（`last_entities/last_action`）没跟着 TTL 作废，`前门锁着吗` 隔很久再说 `把门打开` 仍直接锁前门；③待确认时说新命令，旧动作被静默丢弃，用户以为两个都办了。
- 改动（`conversation_assistant.py`）：
  - `STRICT_CONFIRM` 补 `确认一下/是的/对/对呀/没问题/开/关/就这样`（`开`/`关` 来自 `开吧`/`关吧` 去尾），`_is_strict_confirm()` 改为循环剥句末语气词+`一下`，直到不再变化；仍是整句比对，`对，是卧室灯` 依旧不算确认。
  - `_load_context()` 超时（`CONTEXT_TTL=300`）从只清 `pending/clarify` 改为整条上下文作废（含 `last_entities/last_action`），并记下 `_expired`/`_expired_names`。
  - 新增 `_note` 提示通道：原 `_async_process` 拆成 `_async_process`（包装，把提示拼进播报）+ `_process_once`（原逻辑）；丢弃待确认时提示「前门的操作已取消」，例如 `前门开一下` → `打开客厅灯` → 「客厅灯已打开（前门的操作已取消）」。
  - 过期后紧跟确认或点名时明确提示：「之前那个操作已经过期了，再说一遍要做什么吧」/「刚才那个操作已经过期了，再说一遍要做什么吧」，不再静默走闲聊。
  - `pending` 增加 `label` 字段（危险设备名拼接），供取消提示使用。
- 验证：`py_compile`（conversation_assistant / conversation）通过；`probe_test.py` 新增 8 组：12 种确认说法全部正常执行、`算了/不要` 正常取消、跨轮状态→动作承接、澄清超时后点名给过期提示、一句问灯+调亮、一句两个动作、重复模糊命令、确认后再确认走闲聊；`clarify_test.py` 9 组、`edge_test.py` A~D、`ca_test2.py` 全流程、`state_test.py` 34 条、`stream_test.py` 全绿。
- 备份：改动前 `e02ad16`（2026.12.7.8）。

## 2026-12-07 12:37 2026.12.7.8：危险确认收窄、候选>3 也反问、上下文加 TTL、子句共享实体
- 原因：7.7 边界复核发现四个问题——①`CONFIRM_WORDS` 含「对」，待确认时一句「对，是卧室灯」就把前门解锁了；②候选超过 3 个直接放弃反问，落到闲聊；③`_contexts` 只有 32 个上限没有时间戳，很久前的待确认一句「确认」还会执行；④`前门锁着吗，把门打开` 前段已锁定前门，后段仍反问。
- 改动（`conversation_assistant.py`）：
  - 新增 `STRICT_CONFIRM` 与 `_is_strict_confirm()`：整句（去掉首尾标点和句末语气词）就是 确认/确定/执行吧/好的/可以/行 等才算确认；句子里带设备名、纠正内容一律不算。待确认分支改用该判定，且 `normalized.correction` 优先清掉待确认，避免误执行。
  - `clarify_action()`：候选超过 3 个时只列前 3 个并补一句「都不是的话说一下具体名字」；完整候选存到 `clarify['all']`，`_resolve_clarify()` 按 `all` 匹配名字，用户说被藏起来的第 4、5 个也能直接执行。
  - `_contexts` 每条加 `ts`，新增 `CONTEXT_TTL = 300`；`_load_context()` 超过 5 分钟就把 `pending`/`clarify` 清空（`last_entities`/`last_action` 保留用于「关掉它」这类追问）。
  - 新增 `_target_key()`（去请求词/动作词的设备关键词，`clarify_action` 复用）；`device_match()` 没锁定实体时，用该关键词在上一轮实体里唯一命中就承接；`query_match()` 把句中点名的实体写入 `_last_entities`，让同句后段直接用上前段的设备。
- 验证：`py_compile`（conversation_assistant / conversation）通过；`clarify_test.py` 9 组全绿——①`前门锁着吗，把门打开`→「前门已上锁；要给前门执行这个操作，说「确认」我再动」→`确认`→`lock.unlock lock.front`②`前门开一下`→`对，是卧室灯`→闲聊、**不下发 unlock**③`前门开一下`→`确认`→正常解锁④5 盏灯`把灯打开`→「是客厅灯、卧室灯、走廊灯吗，都不是的话说一下具体名字？」→`书房灯`→`light.turn_on light.desk`⑤`把门打开`→`第一个`→`确认`→解锁⑥待确认 `ts` 调到 400 秒前→`确认`→闲聊（不执行）⑦另一会话 `确认` 不继承⑧混合句拆句⑨普通单句/天气不受影响；`edge_test.py` A~D 复现全部转为安全行为；`ca_test2.py`、`state_test.py` 34 条、`stream_test.py` 全过。
- 备份：改动前 `4e36e57`（2026.12.7.7）。

## 2026-12-07 12:30 2026.12.7.7：按 conversation_id 存会话上下文，反问后接着办
- 原因：用户提出「不确定就反问，下一轮用会话 ID 的上下文继续处理」。之前 `_pending/_last_entities/_last_action` 是集成级全局变量，多设备/多会话共用，也没法反问「是哪个设备」。
- 改动：
  - `conversation.py` 把 `user_input.conversation_id` 传给 `async_process`；`conversation_assistant.py` 改为 `async_process(text, conversation_id=None)`，每个会话在 `_contexts` 里独立存 `{pending, last_entities, last_action, clarify}`，最多 32 个（超出按插入顺序淘汰最早的）。
  - 新增 `clarify_action()`：有动作但没锁定设备时，用去掉请求词/动作词后的关键词去实体名里找候选（≤3 个），反问「是前门吗？」并把动作、参数、候选存进该会话的 `clarify`。
  - 新增 `_resolve_clarify()`：下一轮说设备名、`第一个/第二个`、或候选唯一时直接说「确认」，都能接着执行；换话题则丢弃澄清。
  - 新增 `_split_clauses()` / `_async_dispatch()`：一句话里既有查询又有命令时按 `，。；！` 拆成 2~3 段分别跑再合并播报（问候语段会被丢掉）。
  - 顺手修 `_run_pending()` 的播报：危险动作确认后原来念「前门已经准备就绪」，现在念真正的执行结果「前门已解锁」（`device_match` 收集 `danger_speech`）。
- 验证：`py_compile`（conversation_assistant / conversation）通过；新增 `clarify_test.py` 多轮桩测全绿——①`前门锁着吗，把门打开`→「前门已上锁；……是前门吗？」②`前门`→确认提示 ③`确认`→`lock.unlock lock.front`、播报「前门已解锁」④`把门打开`→反问 ⑤`第一个`→确认提示 ⑥`确认`→执行 ⑦另一个会话 `确认` 不继承上条待确认（走闲聊）⑧`帮我把客厅灯打开，客厅温度多少`→「客厅灯已打开；客厅温度26.5°C」；`ca_test2.py` 全流程与单测、`state_test.py` 34 条、`stream_test.py` 均通过。
- 备份：改动前 `708d2e4`（2026.12.7.6）。

## 2026-12-07 12:23 2026.12.7.6：修「在吗，帮我把灯打开」被当查询
- 原因：推送前回归发现两句误判。①「在吗，帮我把客厅灯打开」：`在吗` 触发查询词、`开着` 又被当成 turn_on，`query_match` 抢答成「客厅灯关着」，灯没开；②「你好呀」经过问候词+语气词处理后只剩「呀」，闲聊拿不到原句。
- 改动：
  - `normalizer.py` 新增 `GREETING_PREFIX` / `GREETING_TAIL`，句首 `在吗/在不在/你好/小助手/嗨` 连同逗号一起剥掉；剥完只剩语气词（呀/啊/呢/哦/嘛/吧/哈/喽/哇）就不动，保留整句问候。
  - `conversation_assistant.py` 新增 `REQUEST_WORDS = ('帮我','请帮','麻烦','给我','把','替我')`；`query_match` 在 `intent.action` 不为空时，只要句子里有请求词就直接让给控制路径，不再拦成查询；顺手删掉已无引用的 `READONLY_DOMAINS`。
- 验证：`py_compile` 通过；`ca_test2.py` 重回全绿——「在吗，帮我把客厅灯打开」→ `light.turn_on light.living`、「帮我把客厅灯开一下好吗」→ 开灯、「你好呀」→ 保留「你好」走闲聊、「前门锁着吗」「客厅灯还开着吗」「插座开着吗」「扫地机在充电吗」仍正常查询；`state_test.py` 34 条、`stream_test.py` 全过。
- 已知限制：「前门锁着吗，把门打开」这种一句里既问状态又下命令的混合句仍只命中查询侧、不会自动执行（先问后控一次说完的场景建议拆两句）。
- 备份：改动前 `a784563`（2026.12.7.5）。

## 2026-12-07 11:45 2026.12.7.5：实体状态全部中文化 + 可控实体也能问状态
- 原因：用户问「所有状态支持中文翻译了吗」，实际只有 `on/off/unavailable/unknown` 和天气状态是中文，`locked/open/heat_cool/docked/armed_away/not_home` 等全按英文原值念出来；同时「前门锁着吗」「客厅灯还开着吗」这类对可控实体的状态询问被只读域过滤掉，落到闲聊。
- 改动：
  - 新增 `state_text.py`：`WEATHER_STATE`（15 键，从主文件迁入）、通用 `STATE_TEXT`、按域 `DOMAIN_STATE_TEXT`（light/switch/input_boolean/fan/humidifier/siren/remote/plug/lock/cover/valve/media_player/climate/water_heater/vacuum/lawn_mower/alarm_control_panel/timer/automation/script/scene/person/device_tracker/sun/update/camera/calendar/schedule/button/weather）、`BINARY_DEVICE_CLASS`（door/window/lock/motion/occupancy/presence/moisture/smoke/CO/gas/safety/tamper/vibration/sound/battery/battery_charging/plug/power/problem/connectivity/running/update/heat/cold/light/doorbell）；`text_for(domain, value, device_class)` 优先级 device_class → 域表 → 通用表 → 原值，`state_text(state)`、`item_text(item)`。
  - 接入点：域名列表播报（原模板渲染改 python 循环，`；` 连接）、多实体列表播报（并用 `weather_day_label` 替掉「index 0 = 明天」的硬编码）、`query_match`、`device_match` 实体字典新增 `state_text`；`conversation.py` 的 `extra_data` 增加 `state_text` 字段（前端可选用，`state` 原值保留）。
  - `query_match(text, intent=None)`：不再限定只读域，而是「只要没有真的控制动作就允许查询」——有动作时仅在出现 `吗/没/状态/怎么样/咋样/什么/几` 这类问句标记时才按查询处理，避免「灯开着吗」里的「开着」被当成 turn_on；`intent_parser.QUERY_WORDS` 补 `锁着吗/锁了吗/开着吗/关着吗/亮着吗/在充电吗/有更新吗/报警没/在吗/运行吗`。
- 验证：`python -m py_compile`（state_text/conversation_assistant/conversation/intent_parser）通过；`state_test.py` 34 条状态翻译用例全过（灯/开关/锁/窗帘/空调/热水器/扫地机/割草机/警报/播放器/人/太阳/更新/自动化/警报器/定时器/天气/门磁/人体/水浸/电池/数值/离线/未知）；`ca_test2.py` 28 条控制与查询用例全过，新增「前门锁着吗→前门已上锁」「客厅灯还开着吗→客厅灯关着」「插座开着吗→插座关着」「扫地机在充电吗→扫地机在充电座」，且「电视音量调到30」仍走控制不下发查询。
- 备份：改动前 `beb9c68`（2026.12.7.4）。

## 2026-12-07 17:25 2026.12.7.4：天气意图扩到一周/区间/分时/生活建议
- 原因：用户要「查一周的天气这种，把能想到的都写上」，原来的天气意图只念当前 + 明后天两天，覆盖不了区间、分时、指标和生活建议。
- 改动：
  - `weather_match()` 重写：关键词扩充到 40 个（温度/多少度/几度/预报/一周/几天/体感/露点/气压/能见度/降水量/降水概率/云量/阵风/风大/大风/有风/风向/往哪吹/潮/闷/干不干/日出/日落…）；当前段只念实体名+天气状况+现在温度，点名指标才补（体感、湿度、风向风速、阵风、露点、气压、能见度、云量、紫外线）。
  - 新增 `parse_day_count()`（一周/三天/5天，正则 `[一两二三四五六七1-7]天(?!气)` 避免「周三天气」被当成三天）、`parse_weekdays()`（支持「周六周日」多天）、`pick_forecast()`（一周/这周/下周/周末/周X/大后天/后天/明天/今天/冷不冷热不热默认今天）。
  - 新增分时：说「白天/晚上/上午/下午/夜间」走 `twice_daily`（用 `is_daytime` 选段），说「几点/什么时候/每小时/接下来」走 `hourly`；`async_forecast()` 增加 `forecast_type` 参数，`MAX_WEATHER_FORECAST = 8`、`MAX_FORECAST_DAYS = 7`。
  - 新增生活建议：带伞（降水概率 ≥40% 或雨雪天）、穿衣（`clothing_advice()` 按最高温分五档）、冷不冷/热不热；日出日落走 `sun.sun` 的 `next_dawn/next_dusk`；空气质量/PM2.5 走 `sensor_by_keyword()` 找传感器，没有时明确说「监测不到」。
  - 兜底：预报天数不够说「只查到了 N 天」、区间查不到说「没有查到这段的预报」、多个天气实体没说区域继续反问；天气播报长度放宽到 320 字（`intent_result()` 增加 `limit` 参数）。
- 验证：`python -m py_compile` 通过；`ca_test2.py` 桩测 26 条天气用例通过——今天/明天/周三/周末/周六周日/一周/这周/未来三天/下周/白天/晚上/几点下雨/风大/风往哪吹/湿度/潮不潮/紫外线/冷不冷/穿什么/带伞/日出/日落/空气质量无传感器；「周三天气」不再误判成 3 天。
- 备份：改动前 `2f007d9`（2026.12.7.3）。

## 2026-12-07 16:40 2026.12.7.3：新增天气查询意图
- 原因：用户问「有没有查天气的意图」。原来只有说到天气实体全名（如「家里的天气」）才会命中旧的列表分支，`今天天气怎么样` 这类自然说法落不到任何意图。
- 改动：`conversation_assistant.py` 新增 `weather_match()`，在 `query_match` 之前接入；`WEATHER_WORDS` 命中即进入天气意图（天气/气温/下雨/下雪/刮风/风力/雾霾/紫外线/空气质量/带伞/穿什么/冷不冷/热不热/湿度）；目标选择顺序为「区域 → 实体名 → 唯一实体」，多个天气实体且没说区域时反问「有多个天气实体：A、B，你想查哪个？」；播报当前天气、当前温度（带 unit）、点名的指标（湿度/风速/气压/能见度/紫外线/露点），说「明天/后天/未来/预报/带伞/穿什么」时附明后两天最高最低与降水概率（复用 `async_forecast()`，走 `weather.get_forecasts`）；问「下雨」但当前不是雨雪天时补一句「现在没在下雨」；句子里已点名别的设备（如「空调湿度多少」）时让位给设备路径。
- 验证：`python -m py_compile` 通过；桩测通过——`今天天气怎么样`→「家里的天气晴，现在18°C」、`湿度多少`→补「湿度62%」、`明天要下雨吗`/`明天要带伞吗`→附明天雨 15/8 度、降水概率 80% 与后天多云、`外面冷不冷`→当前天气、点名设备的湿度问句不误走天气。
- 备份：改动前 `7691eab`（2026.12.7.2）。

## 2026-12-07 16:05 2026.12.7.2：回复改流式输出
- 原因：用户要求「把返回改成流式的吧」。长回复（多设备状态、天气、闲聊）整段合成语音前要等全文，改成按句推送让 Assist 边收边播。
- 改动：`conversation.py` 新增 `split_stream_chunks()`（按 `。！？；，、` 与 24 字切块，拼回必须与原文一致）、`_speech_parts()`/`_set_speech()` 抽公共取写播报、`_async_stream_result()` 用 `chat_log.async_add_delta_content_stream()` + `conversation.async_get_result_from_chat_log()` 走流式，并把 `extra_data`（被控实体）回写到结果上，前端仍能看到设备卡片；实体设 `_attr_supports_streaming = True`。流式不可用或抛异常时自动回退到原来的整段 `ConversationResult` 路径（`getattr` 探测，旧版 HA 不受影响）；流式成功时不再重复 `_add_chat_log`，避免聊天记录重复。
- 验证：`python -m py_compile conversation.py` 通过；`stream_test.py` 桩测通过——切块拼接与原文一致、两段推送后 `async_get_result_from_chat_log` 文本一致、`extra_data` 保留、不支持流式时回退 `None`、空文本不进入流式。
- 备份：改动前 `c989ad0`（2026.12.7.1）。

## 2026-12-07 15:20 2026.12.7.1：全实体语音控制 + 中文口语化
- 原因：用户要求「适配 HA 所有实体」「尽量适配中文口语化」，并明确一次全做（A–F 全部域、不分期、查询全覆盖、安全域必须说确认、隐含意图也要）。
- 改动：
  - 新增 `normalizer.py`：口语归一化 11 步——ASR 同音纠正（小艾/光闭/客庭/空条等 17 条）、纠错句（不是X是Y / 不对 / 错了）、取消词、客套前缀、填充词、口吃折叠、程度词→步长并记方向、绝对值（一半/三成/最亮…）、中文数字转阿拉伯（仅在 度/%/分/秒/小时/档 位置）、否定词、句尾语气词。
  - 新增 `intent_parser.py`：约 60 个动作词（按词长倒序）归一到 on/off/toggle/set/increase/decrease/press/trigger/run/activate/start/pause/dock/locate/prev/next/mute/play/stop，另含查询词、确认词、模式词、风速、色温、时长、音源。
  - 新增 `domain_table.py`：45 个域的 `DOMAIN_CAPS`（services / params / dangerous / readonly）、中文别名表（灯/开关/插座/窗帘/风扇/空调/加湿器/热水器/播放器/扫地机/割草机/警笛/遥控器/自动化/脚本/场景/按钮/阀门/门锁/警报/计时器/计数器）。
  - 新增 `device_control.py`：统一执行层，按域生成服务调用 + 中文播报；`supported_features` 位校验（窗帘位置、空调温度/风速/摆风、播放器音量、热水器）；`expand_domain_targets()` 做批量筛选；颜色复用 `LIGHT_COLORS`。
  - `conversation_assistant.py`：`async_process` 改为 normalize → 取消/否定/纠错 → 待确认拦截 → semantic → 统一 `device_match`（实体/区域/多区域/批量/参数）→ `follow_up_match` → `query_match` → `implied_match` → 闲聊；新增 `map_action`（开/关按域改写：窗帘 open、场景 activate、门锁 unlock、警报 arm_*、扫地机 start）；新增危险动作二次确认（`siren.turn_on`、`valve.open`、`lock.unlock`、`alarm_control_panel.disarm/trigger`，说「确认」才执行）；删除 `activate_match`/`trigger_match`/`light_match`/`media_player_match`/`climate_match`/`batch_match`/`turn_match` 七个旧 matcher 与旧 `follow_up_match`；`follow_up_match` 支持相对调节作用于上一轮设备（灯亮度、音量、空调温度、窗帘位置）与「关掉它」「打开它」；`query_match` 只读查询（sensor/binary_sensor/weather/person/device_tracker/camera/update/image 等）绝不下发服务；`implied_match` 支持「客厅太暗了」开该区域灯、「有点冷/热」调该区域空调，无区域时仅在设备唯一时兜底；纠错句沿用上一句动作；灯原本是关的时「亮一点」直接给 50% 而不是 10%。
  - `manifest.json`：2026.12.6.4 → 2026.12.7.1；README 补全实体域与口语指令。
- 验证：`python -m py_compile conversation_assistant.py normalizer.py intent_parser.py domain_table.py device_control.py` 通过；`ca_test2.py` 桩测 20 条直通用例 + 8 条全流程用例全部符合预期（开灯、亮一点 50%、亮度 50%、蓝色、暖光、关闭所有灯 3 次调用、客厅+卧室多区域、音量 30、声音小点、窗帘一半、空调 26 度、制冷模式、扫地机回充、前门开→说确认才 `lock.unlock`、温度查询、插座关闭、别关灯不执行、客厅太暗→开灯、空调有点热→降温、闲聊兜底、关掉它、不对是卧室灯、算了取消）。
- 备份：改动前 `f1cbe46`（2026.12.6.4）。按用户要求本轮只本地提交，不推送远端。

## 2026-12-07 10:58 2026.12.6.4：移除微信定位
- 原因：用户明确「不要微信定位了」，该功能依赖微信发来的坐标文本，实际很少使用，还带模板与 zone 依赖。
- 改动：删除 `conversation_assistant.py` 的 `wechat_match()` 方法、`async_process()` 中的调用分支、`WECHAT_RE` 常量；README 无相关条目，无需改。
- 验证：`python -m py_compile` 通过；组件目录与 README grep `wechat|WECHAT|微信` 仅命中 CHANGELOG 历史条目。
- 备份：改动前 `84c123b`（2026.12.6.3）。

## 2026-12-06 23:12 2026.12.6.3：继续优化（批量指令 / 多区域 / 语义索引 / 取数精度 / TTS 缓存）
- 原因：上一轮审查列出的第二批可优化点，按「先体验、后性能」的顺序落地：批量控制、多区域、数值解析歧义、每句全量遍历实体、TTS 重复请求、聊天记录缺失。
- 改动：
  - `semantic.py`：新增名称/别名倒排索引 `_name_index()` + `lookup()`（5 秒缓存），`update()` 改为索引命中，别名命中也能保留实体；新增 `_domains` 集合做域名精确查询；新增 `find_areas(text)` 按「和/、/还有/以及/跟/，」拆多区域；`findAll_entity(area, word=None)` 支持外部传入设备词（多区域共用同一个「灯」）；`in_aliases` 改 `any()`；`update()` 名称长优先、匹配后从命令中剔除。
  - `conversation_assistant.py`：新增 `batch_match()`——「打开所有灯」「关闭客厅全部开关」「打开全屋窗帘」，按名词取域（灯/照明/开关/插座/窗帘/风扇/空调），带区域时用区域实体限定，`cover`/`lock`/`media_player` 自动换服务；`turn_match()` 改 `find_areas()` 支持「打开客厅和卧室的灯」，共用区域设备词；`light_match()` 亮度与颜色合并成一次 `light.turn_on`，支持「调到20%」写法，数值 `1..100` 钳制；`media_player_match()`/`climate_match()` 数值改为取关键词后的数字（「2号电视音量调到30」不再取到 2），音量 `0..100`、湿度 `0..100`；正则全部提到模块常量（`TRACK_RE`/`LIGHT_COLOR_RE`/`VOLUME_UP_RE`/`VOLUME_DOWN_RE`/`WECHAT_RE`/`NUMBER_RE`/`PERCENT_RE`），`(上|下)[一|1]` 修正为 `(上|下)(一|1)`；新增追问「再大声点/再小声点」作用于上一轮播放器；`wechat_match()` 无 `zone.home` 时不再拼家的距离（原来会模板报错）；多实体状态回复上限放宽到 300 字，其余仍 160；批量/开关回复去掉「打开灯客厅灯」的重复域名词。
  - `conversation.py`：回复写入 `chat_log`（`AssistantContent` + `async_add_assistant_content_without_tools`，缺失或异常时静默跳过），前端能看到历史对话。
  - `tts.py`：有道 TTS 增加 64 条 LRU 音频缓存，相同播报不再重复请求。
  - `haier.py`：兜底机器人捕获全部异常（只记 debug），不会因网络/解析异常打断整轮对话；注释明确「内置凭据不对外暴露」。
  - `manifest.json`：2026.12.6.2 → 2026.12.6.3；README 补批量/多区域/追问音量/百分比写法。
- 验证：`python -m py_compile` 全文件通过；`sem_test.py` 桩测通过（`update`/`lookup`/`find_entity_multiple`/`find_area`/`find_areas`/`findAll_entity(word)`/域名查询）；`ca_test.py` 桩测通过：打开所有灯（3 灯 3 次调用）、关闭客厅全部灯（1 灯）、亮度 50%、颜色蓝色、调到 20%、音量 30%、声音小点、上一首、空调 26 度、客厅+卧室两灯、追问再亮一点（78%→88%）、追问声音大点（`volume_up`）。
- 备份：改动前 `5acbb74`（2026.12.6.2）。

## 2026-12-06 22:40 2026.12.6.2：海尔兜底凭据不再暴露到集成选项
- 原因：用户明确要求「海尔是内置兜底用的，不要提到集成选项里」，避免把兜底能力变成可配置项。
- 改动：移除选项页的 `haier_user_id` / `haier_device_id`；`conversation_assistant.py` 与 `entity_assistant.py` 直接调用内置默认凭据；`diagnostics.py` 去掉对应打码逻辑；`translations/en.json`、`translations/zh-Hans.json`、`strings.json` 与 README 同步删除这两项。`haier.py` 保留可选参数和内置默认值（仅内部可调，界面不暴露）。
- 验证：`python -m py_compile` 通过；4 个 JSON 解析通过；组件目录 grep `haier_user_id|haier_device_id` 仅命中 `haier.py` 内部函数参数。
- 备份：改动前 `e7a8b5f`（2026.12.6.1）。

## 2026-12-06 22:10 2026.12.6.1：按代码审查清单修复（必崩 bug + 解析修正 + 资源/工程清理）
- 原因：审查发现 7 处会直接报错或静默失效的问题（`vars` 拼接、`hass.create_task` 在现行 HA 不存在、`Template.async_render` 未 await、duration 提醒 `strptime` 崩溃、实体/状态空值未防护、卸载 `KeyError`），另有颜色/音量/区域解析歧义与 HTTP 资源未复用等一批问题。
- 改动：
  - P0：`wechat_match` 的 `vars` → `var_str`；`call_service` 改用 `hass.async_create_task(... async_call(..., blocking=True))`；`template()` 改 async，按 `inspect.isawaitable` 兼容新旧 `async_render`；`util_recognizer` 的 duration 分支先得到 datetime 再格式化，时间比较改为 datetime 比较；`semantic` 的 `find_entity/find_entity_multiple/find_entity_name/find_entity_like/find_area/findAll_entity` 全链路空值防护；`__init__.py` 卸载改 `hass.data.pop(..., None)` 且仅卸载成功才清理；`conversation.py` 对 `states.get()`、`speech`、`hass.data` 缺失做防护。
  - 解析：颜色词按长度倒序（「深蓝色」不再被「蓝色」抢先）；音量类指令提前到「播放」之前；区域名按长度倒序并用 `re.escape` 构造交替；`create_matcher` 对普通片段 `re.escape` 并加 `lru_cache`；天气改走 `weather.get_forecasts`（保留 `forecast` 属性兜底），只播今天+明后两天。
  - 体验：回复里的英文 domain 换成中文（灯/窗帘/门锁…）；语音回复超过 160 字在标点处截断；新增追问「再亮一点 / 再暗一点 / 关掉它」（记住上一轮实际控制的实体）；脚本回复改用实体名。
  - 资源：TTS / 海尔统一用 `async_get_clientsession` + 显式超时 + 状态码与异常处理；海尔 `userId/deviceId` 提到集成选项（留空用内置默认值）；`ms_recognizers_suite` 同步解析移入 executor；新增 `diagnostics.py`（凭据打码）。
  - 工程：`config_flow.py` 去掉未使用的 `errors`、`del` 改 `pop`、补海尔两个字段与说明；新增 `strings.json`、`translations/zh-Hans.json`，`en.json` 删废弃 `tv_id`；README 补天气/追问/海尔配置。
  - `manifest.json`：2026.12.5.6 → 2026.12.6.1。
- 验证：`python -m py_compile` 全部通过；`manifest.json` / `strings.json` / `en.json` / `zh-Hans.json` 解析通过；组件目录 grep `hass.create_task|vars +|del hass.data|aiohttp.ClientSession(` 零命中；桩测通过：`create_matcher`（含正则字符转义）、`get_calendar_datetime`（duration / datetime / 空输入）、`semantic` 的 `update / find_entity_multiple / find_area / findAll_entity`。
- 备份：改动前 `585177f`（2026.12.5.6）。

## 2026-12-05 21:45 2026.12.5.6：移除网页对话引擎（豆包 / 元宝），回归纯本地规则
- 原因：元宝账号直连测试中被风控封停（`401 code 23000`、页面变「未登录」）；豆包网页接口同样依赖真实设备参数与登录态，风险与收益不划算。用户决定不再用网页登录态当对话引擎，「元宝跟豆包都删掉」。
- 改动（等价回退到引引擎之前的 2026.11.30 形态，只保留品牌图标）：
  - `config_flow.py`、`conversation_assistant.py`、`conversation.py`、`translations/en.json`、`README.md` 恢复为 `37dbf22`（2026.11.30）版本：删掉「聊天引擎」选项页、`chat_provider` 相关分支、`supports_streaming` 的网页流式路径，回复重新走内置规则 / 海尔机器人。
  - 删除 `web_assistant.py`（加载项 HTTP 客户端）。
  - 删除 `translations/zh-Hans.json`（该文件是引擎版本才新增的，回到只保留 `en.json`；`en.json` 内容本身是中文，界面语言不受影响）。
  - `manifest.json`：2026.12.5.4 → 2026.12.5.6。
  - 上一轮未提交的 `web_direct.py`（元宝直连）与所有工作区改动已回滚。
- 验证：`python -m py_compile`（config_flow / conversation_assistant / conversation）通过；manifest 与 `en.json` 解析通过、manifest 无 BOM；组件目录 grep `web_assistant|WebAssistant|chat_provider|doubao|豆包|元宝|yuanbao|vault` 零命中。
- 备份：改动前 `f7e9f81`（2026.12.5.4）。

## 2026-12-05 21:20 2026.12.5.4：修流式空产出导致的 “Last content … not an AssistantContent”
- 原因：网页助手失败时会静默结束（错误只写进 `last_error`，不抛出），流式一个 delta 都没产出；`_async_stream_answer` 却在异常分支里才做“零产出就降级”的判断，于是继续调 `async_get_result_from_chat_log`，chat_log 末尾仍是用户消息，HA 直接报 `Last content in chat log is not an AssistantContent`，整轮没有回复。
- 改动：`conversation.py` 把 `if not emitted: return None` 移到 `try/except` 之后，无论正常结束还是异常结束，只要没产出内容就降级到非流式（内部再走内置兜底），不再取空 chat_log。
- 验证：`python -m py_compile` 通过；路径推演：网页助手失败 → 流式零产出 → 返回 None → 非流式 → 再失败 → 海尔兜底，全程不再触发该异常。
- 备份：改动前 `cd4222d`（2026.12.5.3）。

## 2026-12-05 20:10 2026.12.5.3：更换品牌图标与 logo
- 原因：原 `brand/` 图（蓝色麦克风 + 绿色气泡）观感粗糙，与集成整体视觉不匹配。
- 改动：
  - `brand/icon.svg` 改为矢量重绘：紫色渐变圆角方形（#6435F2 → #B15CFA）+ 白色麦克风 + 三道声波，背景透明。
  - `brand/icon.png`（256×256）、`brand/logo.png`（512×512）由该 SVG 用 Chrome 无头按 2x 渲染后缩放输出，透明底、LANCZOS 重采样。
  - `manifest.json`：2026.12.5.2 → 2026.12.5.3（仅资源与版本号变化，无代码逻辑改动）。
- 验证：PNG 为 RGBA 且四角 alpha=0；512 logo 内容区 (12,12)-(500,500) 居中满幅；缩到 28px 预览仍可辨识麦克风与声波。
- 备份：旧图（icon.png / logo.png / icon.svg）取自 `HEAD`，存放于 `C:\Users\admin\AppData\Local\Temp\va_brand_backup_20261205\`。

## 2026-12-05 18:50 2026.12.5.2：网页引擎改流式
- 原因：网页助手要逐字回答，不能等整段再下发。
- 改动：
  - `web_assistant.py` 新增 `async_chat_stream`：POST `/api/assistant/chat` 时带 `stream: true`，按 SSE 读 `delta` / `done` / `error`，逐段产出增量。
  - `conversation_assistant.py`：原 `async_process` 拆成 `async_rules`（只跑规则，全不命中返回 None）+ `async_chat_only`（只跑聊天引擎）；新增 `can_stream` 与 `async_stream_reply`。
  - `conversation.py`：实体加 `_attr_supports_streaming = True`；规则没命中且启用网页引擎时，用 `chat_log.async_add_delta_content_stream(self.entity_id, stream)` 增量写入，最后用 `conversation.async_get_result_from_chat_log` 收口；流式一个字都没出来则退回非流式兜底。规则命中路径仍返回 `IntentResponse`，行为不变。
  - `manifest.json`：2026.12.5.1 → 2026.12.5.2。
  - `README.md`：补充流式说明与 TTS 限制。
- 验证：`python -m py_compile` 通过；接口签名按 HA 2026.11.3 源码核对（`ChatLog.async_add_delta_content_stream` / `conversation.async_get_result_from_chat_log` / `_attr_supports_streaming`）。
- 备份：改造前 `1f9bccd`。


## 2026-12-05 18:20 2026.12.5.1：新增「聊天引擎」，可选豆包 / 元宝网页版
- 原因：规则没命中的句子原来只能给海尔机器人，官方大模型 API 收费而网页版免费；需要复用「浏览器凭据库」加载项里的网页登录态作答，同时保证现有本地控制行为一点不变。
- 改动：
  - 新增 `custom_components/conversation_assistant/web_assistant.py`：加载项 HTTP 客户端（`/api/health`、`/api/check`、`/api/assistant/chat`），含默认提示词（语音 2 句 60 字 / 屏幕 5 行）。
  - `conversation_assistant.py`：新增 `chat_provider`（`default` / `doubao` / `yuanbao`，默认 `default`）；`async_process` 增加 `conversation_id` 参数；`chat_robot` 先走网页助手，失败自动回退海尔机器人，再失败才是「无法识别这个命令」。
  - `conversation.py`：把 `conversation_id` 传下去；实体属性新增 `chat_provider` / `chat_source` / `chat_error`。
  - `config_flow.py`：选项入口改为菜单（「实体映射」原表单原样保留 + 新增「聊天引擎」页）；选豆包/元宝保存前强制校验加载项是否安装（`/api/health`）与站点是否已登录（`/api/check`），任一不通过都不保存。保存时与旧 options 合并，不再覆盖实体映射。
  - `translations/en.json`、新增 `translations/zh-Hans.json`：菜单、引擎字段、两类拦截文案。
  - `manifest.json`：2026.11.30 → 2026.12.5.1。
  - `README.md`：新增「聊天引擎」章节与已知限制。
- 验证：`python -m py_compile` 通过；依赖加载项 0.5.0，需与之一并更新后再做真机验证。
- 备份：改造前 HEAD `37dbf22`（`git show 37dbf22:custom_components/conversation_assistant/conversation_assistant.py` 可回看）。
