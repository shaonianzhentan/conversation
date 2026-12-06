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
        return {
            'last_text': self._last_text,
            'reply': self._last_reply,
        }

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
                    'state': state.state
                })
            intent_response = conversation_assistant.intent_result(
                message, {'entities': entities} if entities else None)
        else:
            intent_response = await conversation_assistant.async_process(text)

        speech = (intent_response.speech or {}).get('plain') or {}
        reply = speech.get('speech')
        if reply is not None:
            self._last_reply = reply
            self._last_text = text
            self.async_write_ha_state()
            self._add_chat_log(chat_log, user_input, reply)

        return conversation.ConversationResult(
            response=intent_response,
            conversation_id=conversation_id,
            continue_conversation=False,
        )
