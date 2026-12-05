# 变更记录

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
