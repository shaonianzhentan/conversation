from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.components import conversation
from homeassistant.const import MATCH_ALL
import logging

from .entity_assistant import EntityAssistant
from .conversation_assistant import ConversationAssistant
from .manifest import manifest

_LOGGER = logging.getLogger(__name__)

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
        self._attr_supports_streaming = True
        self.entity_assistant = EntityAssistant(hass, entry.options)
        self._last_text = ''
        self._last_reply = ''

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
        assistant = self.hass.data.get(manifest.domain)
        return {
            'last_text': self._last_text,
            'reply': self._last_reply,
            'chat_provider': getattr(assistant, 'chat_provider', 'default'),
            'chat_source': getattr(assistant, 'last_source', ''),
            'chat_error': getattr(assistant, 'last_error', ''),
        }

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Process the user input."""
        conversation_id = user_input.conversation_id
        conversation_assistant = self.hass.data[manifest.domain]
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
            state = self.hass.states.get(entity_id)
            entities = [
                {
                    'id': entity_id,
                    'name': state.attributes.get('friendly_name'),
                    'state': state.state
                }
            ]
            intent_response = conversation_assistant.intent_result(message, {
                'entities': entities
            })
        else:
            # 本地规则单独跑一遍：命中就走原来的 IntentResponse 路径
            rules_response = await conversation_assistant.async_rules(text)
            if rules_response is not None:
                intent_response = rules_response
            elif conversation_assistant.can_stream:
                streamed_result = await self._async_stream_answer(
                    user_input, text, conversation_id, chat_log, conversation_assistant
                )
                if streamed_result is not None:
                    return streamed_result
                # 流式一个字都没出来，退回非流式（内部会走内置兜底）
                intent_response = await conversation_assistant.async_chat_only(text, conversation_id)
            else:
                intent_response = await conversation_assistant.async_chat_only(text, conversation_id)

        speech = intent_response.speech.get('plain')
        if speech is not None:
            self._last_reply = speech.get('speech', '')
            self._last_text = text
            self.async_write_ha_state()

        return conversation.ConversationResult(
            response=intent_response,
            conversation_id=conversation_id,
            continue_conversation=False,
        )

    async def _async_stream_answer(
        self,
        user_input: conversation.ConversationInput,
        text: str,
        conversation_id: str,
        chat_log: conversation.ChatLog,
        conversation_assistant: ConversationAssistant,
    ) -> conversation.ConversationResult | None:
        """把网页助手的分片喂给 ChatLog。一个字都没出来就返回 None，让上层降级。"""
        emitted = False

        async def stream():
            nonlocal emitted
            yield {'role': 'assistant'}
            async for delta in conversation_assistant.async_stream_reply(text, conversation_id):
                emitted = True
                yield {'content': delta}

        try:
            async for _content in chat_log.async_add_delta_content_stream(self.entity_id, stream()):
                pass
        except Exception:  # noqa: BLE001 - 流式中途失败也要能收尾
            _LOGGER.exception('流式回答失败')

        # 一个字都没流出来（网页助手失败时会静默结束），必须自己降级，
        # 否则 chat_log 末尾还是用户消息，取结果时会报
        # “Last content in chat log is not an AssistantContent”。
        if not emitted:
            _LOGGER.debug('流式没有产出内容，降级到非流式兜底')
            return None

        last = chat_log.content[-1] if chat_log.content else None
        self._last_reply = getattr(last, 'content', '') or ''
        self._last_text = text
        self.async_write_ha_state()

        builder = getattr(conversation, 'async_get_result_from_chat_log', None)
        if builder is not None:
            return builder(user_input, chat_log)
        return conversation.ConversationResult(
            response=conversation_assistant.intent_result(self._last_reply),
            conversation_id=conversation_id,
            continue_conversation=False,
        )
