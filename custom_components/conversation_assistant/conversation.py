import asyncio
import inspect
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers import intent
from homeassistant.components import conversation
from homeassistant.const import MATCH_ALL

from .entity_assistant import EntityAssistant
from .conversation_assistant import ConversationAssistant
from .manifest import manifest
from .state_text import state_text

_LOGGER = logging.getLogger(__name__)

# 流式播报：按标点把回复切成小块，边出边念
STREAM_CHUNK_SIZE = 24
STREAM_PUNCT = '。！？；\n，、'


def split_stream_chunks(text, size=STREAM_CHUNK_SIZE):
    ''' 切成小块，拼回去必须与原文完全一致 '''
    chunks = []
    buf = ''
    for char in text:
        buf += char
        if char in STREAM_PUNCT and len(buf) >= size // 2:
            chunks.append(buf)
            buf = ''
        elif len(buf) >= size:
            chunks.append(buf)
            buf = ''
    if buf:
        chunks.append(buf)
    return chunks


def stream_deltas(text):
    ''' HA 流式协议：首帧只带 role 开一条消息，之后只带 content 追加 '''
    yield {'role': 'assistant'}
    for chunk in split_stream_chunks(text):
        yield {'content': chunk}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:

    assistant = ConversationAssistantAgent(hass, entry)

    hass.data[manifest.domain] = ConversationAssistant(hass, entry)

    async_add_entities(
        [
            assistant,
        ]
    )

class ConversationAssistantAgent(conversation.ConversationEntity):
    """语音小助手 Conversation Entity."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the agent."""
        self.hass = hass
        self.entry = entry
        self._attr_name = '语音小助手'
        self._attr_unique_id = f"{entry.entry_id}-conversation"
        self._attr_supported_features = (
                conversation.ConversationEntityFeature.CONTROL
            )
        self.entity_assistant = EntityAssistant(hass, entry.options)
        self._last_text = ''
        self._last_reply = ''
        self._stream_error = None
        # 新版 HA 支持流式回复，旧版忽略该属性即可
        self._attr_supports_streaming = True

    @property
    def supported_languages(self):
        """Return a list of supported languages."""
        return MATCH_ALL

    async def async_added_to_hass(self) -> None:
        """Register this entity as a conversation agent."""
        await super().async_added_to_hass()
        conversation.async_set_agent(self.hass, self.entry, self)

    async def async_will_remove_from_hass(self) -> None:
        """Unregister this entity as a conversation agent."""
        conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    @property
    def extra_state_attributes(self):
        """Return state attributes."""
        return {
            'last_text': self._last_text,
            'reply': self._last_reply,
            'stream_error': self._stream_error,
        }

    def _speech_parts(self, intent_response):
        ''' 从意图结果里取出播报文本与实体数据 '''
        plain = (getattr(intent_response, 'speech', None) or {}).get('plain') or {}
        return plain.get('speech'), plain.get('extra_data')

    def _set_speech(self, intent_response, reply, extra_data):
        ''' 把整段文本与实体数据写回意图结果 '''
        speech_type = getattr(intent, 'IntentResponseSpeech', None)
        if speech_type is not None:
            intent_response.async_set_speech(reply, speech_type.PLAIN, extra_data)
        else:
            intent_response.async_set_speech(reply, 'plain', extra_data)

    async def _async_stream_result(self, user_input, chat_log, reply, extra_data):
        ''' 流式输出：把回复按句推送，Assist 可以边收边播；不支持则返回 None '''
        add_stream = getattr(chat_log, 'async_add_delta_content_stream', None)
        build = getattr(conversation, 'async_get_result_from_chat_log', None)
        if add_stream is None or build is None or not reply:
            return None

        async def _delta():
            for delta in stream_deltas(reply):
                yield delta
                await asyncio.sleep(0)

        try:
            async for _ in add_stream(self.entity_id, _delta()):
                await asyncio.sleep(0)
            result = build(user_input, chat_log)
            if inspect.isawaitable(result):
                result = await result
        except Exception as err:  # noqa: BLE001 - 流式失败不影响整段回复
            self._stream_error = f'{type(err).__name__}: {err}'
            _LOGGER.debug('流式输出失败，回退整段回复', exc_info=True)
            return None
        self._stream_error = None

        # 流式只带文本，这里补回实体数据，前端仍能看到被控制的设备
        try:
            self._set_speech(result.response, reply, extra_data)
        except Exception:  # noqa: BLE001
            _LOGGER.debug('流式结果回写实体数据失败', exc_info=True)
        return result

    def _add_chat_log(self, chat_log, user_input, reply):
        """把回复写入聊天记录，供前端与自动化查看（失败不影响回复）"""
        if not reply:
            return
        content = getattr(conversation, 'AssistantContent', None)
        add = getattr(chat_log, 'async_add_assistant_content_without_tools', None)
        if content is None or add is None:
            return
        try:
            add(content(agent_id=user_input.agent_id, content=reply))
        except Exception:  # noqa: BLE001 - 记录失败不应影响语音回复
            _LOGGER.debug('写入聊天记录失败', exc_info=True)

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Process the user input."""
        conversation_id = user_input.conversation_id
        conversation_assistant = self.hass.data.get(manifest.domain)
        if conversation_assistant is None:
            _LOGGER.warning('语音小助手数据未初始化，忽略本次请求')
            return conversation.ConversationResult(
                response=intent.IntentResponse(self.hass.config.language),
                conversation_id=conversation_id,
                continue_conversation=False,
            )

        text = conversation_assistant.trim_char(user_input.text)
        if text == '':
            return conversation.ConversationResult(
                response=conversation_assistant.intent_result('没有接收到控制命令'),
                conversation_id=conversation_id,
                continue_conversation=False,
            )
        # 插件意图
        result = await self.entity_assistant.async_process(text)
        if result is not None:
            message, entity_id = result
            entities = []
            state = self.hass.states.get(entity_id) if entity_id else None
            if state is not None:
                entities.append({
                    'id': entity_id,
                    'name': state.attributes.get('friendly_name') or entity_id,
                    'state': state.state,
                    'state_text': state_text(state)
                })
            intent_response = conversation_assistant.intent_result(
                message, {'entities': entities} if entities else None)
        else:
            intent_response = await conversation_assistant.async_process(
                text, user_input.conversation_id)

        reply, extra_data = self._speech_parts(intent_response)
        if reply is not None:
            self._last_reply = reply
            self._last_text = text
            self.async_write_ha_state()
            # 流式成功时聊天记录由 chat_log 自己写入，失败再手动补
            streamed = await self._async_stream_result(
                user_input, chat_log, reply, extra_data)
            if streamed is not None:
                return streamed
            self._add_chat_log(chat_log, user_input, reply)

        return conversation.ConversationResult(
            response=intent_response,
            conversation_id=conversation_id,
            continue_conversation=False,
        )
