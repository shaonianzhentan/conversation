from __future__ import annotations

from typing import Any
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, OptionsFlow, ConfigEntry
from homeassistant.data_entry_flow import FlowResult
from homeassistant.core import callback

from .manifest import manifest
from .web_assistant import (
    DEFAULT_PROMPTS,
    VaultNotLoggedIn,
    VaultUnreachable,
    WebAssistant,
)

DEFAULT_NAME = '停止控制'
ENTITY_KEYS = ('calendar_id', 'music_id', 'fm_id', 'xiaoai_id', 'xiaodu_id')

PROVIDER_OPTIONS = {
    'default': '内置兜底（本地规则）',
    'doubao': '豆包（网页版）',
    'yuanbao': '元宝（网页版）',
}
MODE_OPTIONS = {
    'voice': '语音模式（2 句 / 60 字）',
    'screen': '屏幕模式（5 行）',
}


class SimpleConfigFlow(ConfigFlow, domain=manifest.domain):

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:

        DATA_SCHEMA = vol.Schema({})

        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=DATA_SCHEMA)

        return self.async_create_entry(title=manifest.name, data=user_input)

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry):
        return OptionsFlowHandler()


class OptionsFlowHandler(OptionsFlow):

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(step_id='init', menu_options=['entities', 'engine'])

    async def async_step_entities(self, user_input=None):
        options = self.config_entry.options
        if user_input is not None:
            data = {**options, **user_input}
            for key in ENTITY_KEYS:
                if data.get(key) == DEFAULT_NAME:
                    data.pop(key, None)
            return self.async_create_entry(title='', data=data)

        # 日历
        calendar_states = self.hass.states.async_all('calendar')
        calendar_entities = {DEFAULT_NAME: DEFAULT_NAME}
        for state in calendar_states:
            entity_id = state.entity_id
            friendly_name = state.attributes.get('friendly_name')
            if friendly_name is not None:
                calendar_entities[entity_id] = f'{friendly_name}（{entity_id}）'

        media_states = self.hass.states.async_all('media_player')

        media_entities = {DEFAULT_NAME: DEFAULT_NAME}
        music_media_entities = {DEFAULT_NAME: DEFAULT_NAME}
        xiaoai_media_entities = {DEFAULT_NAME: DEFAULT_NAME}
        xiaodu_media_entities = {DEFAULT_NAME: DEFAULT_NAME}

        for state in media_states:
            friendly_name = state.attributes.get('friendly_name')
            platform = state.attributes.get('platform')
            entity_id = state.entity_id
            value = f'{friendly_name}（{entity_id}）'

            if platform == 'cloud_music':
                music_media_entities[entity_id] = value
                continue
            if platform == 'xiaodu':
                xiaodu_media_entities[entity_id] = value
                continue
            if state.attributes.get('xiaoai_id') is not None:
                xiaoai_media_entities[entity_id] = value
                continue
            media_entities[entity_id] = value

        DATA_SCHEMA = vol.Schema({
            vol.Optional("calendar_id", default=options.get('calendar_id', DEFAULT_NAME)): vol.In(calendar_entities),
            vol.Optional("music_id", default=options.get('music_id', DEFAULT_NAME)): vol.In(music_media_entities),
            vol.Optional("fm_id", default=options.get('fm_id', DEFAULT_NAME)): vol.In(media_entities),
            vol.Optional("xiaoai_id", default=options.get('xiaoai_id', DEFAULT_NAME)): vol.In(xiaoai_media_entities),
            vol.Optional("xiaodu_id", default=options.get('xiaodu_id', DEFAULT_NAME)): vol.In(xiaodu_media_entities)
        })
        return self.async_show_form(step_id="entities", data_schema=DATA_SCHEMA)

    async def async_step_engine(self, user_input=None):
        options = self.config_entry.options
        errors = {}

        provider = options.get('chat_provider', 'default')
        port = options.get('vault_port', 8765)
        mode = options.get('chat_mode', 'voice')
        prompt = options.get('chat_prompt') or DEFAULT_PROMPTS.get(mode, DEFAULT_PROMPTS['voice'])

        if user_input is not None:
            provider = user_input.get('chat_provider', 'default')
            port = int(user_input.get('vault_port') or 8765)
            mode = user_input.get('chat_mode', 'voice')
            prompt = (user_input.get('chat_prompt') or '').strip() or DEFAULT_PROMPTS.get(
                mode, DEFAULT_PROMPTS['voice'])

            # 选中网页助手时：加载项必须在、对应站点必须已登录，否则不让保存
            if provider in ('doubao', 'yuanbao'):
                try:
                    await WebAssistant(self.hass, port).async_validate(provider)
                except VaultUnreachable:
                    errors['base'] = 'vault_unreachable'
                except VaultNotLoggedIn:
                    errors['base'] = 'vault_not_logged_in'
                except Exception:
                    errors['base'] = 'vault_unreachable'

            if not errors:
                data = {
                    **options,
                    'chat_provider': provider,
                    'vault_port': port,
                    'chat_mode': mode,
                    'chat_prompt': prompt,
                }
                return self.async_create_entry(title='', data=data)

        DATA_SCHEMA = vol.Schema({
            vol.Optional('chat_provider', default=provider): vol.In(PROVIDER_OPTIONS),
            vol.Optional('vault_port', default=port): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            vol.Optional('chat_mode', default=mode): vol.In(MODE_OPTIONS),
            vol.Optional('chat_prompt', default=prompt): vol.All(str, vol.Length(max=4000)),
        })
        return self.async_show_form(step_id='engine', data_schema=DATA_SCHEMA, errors=errors)
