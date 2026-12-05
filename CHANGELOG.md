# 变更记录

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
