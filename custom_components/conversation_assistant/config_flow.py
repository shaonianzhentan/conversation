from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, OptionsFlow, ConfigEntry
from homeassistant.data_entry_flow import FlowResult
from homeassistant.core import callback

from .manifest import manifest

STOP_CONTROL = '停止控制'


class SimpleConfigFlow(ConfigFlow, domain=manifest.domain):

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:

        data_schema = vol.Schema({})

        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=data_schema)

        return self.async_create_entry(title=manifest.name, data=user_input)

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry):
        return OptionsFlowHandler()


class OptionsFlowHandler(OptionsFlow):

    async def async_step_init(self, user_input=None):
        return await self.async_step_user(user_input)

    async def async_step_user(self, user_input=None):
        options = self.config_entry.options
        if user_input is not None:
            # 「停止控制」表示不指定该实体，直接移除对应选项
            for key in ('calendar_id', 'music_id', 'fm_id', 'xiaoai_id', 'xiaodu_id'):
                if user_input.get(key) == STOP_CONTROL:
                    user_input.pop(key, None)
            return self.async_create_entry(title='', data=user_input)

        # 日历
        calendar_entities = {STOP_CONTROL: STOP_CONTROL}
        for state in self.hass.states.async_all('calendar'):
            entity_id = state.entity_id
            friendly_name = state.attributes.get('friendly_name')
            if friendly_name is not None:
                calendar_entities[entity_id] = f'{friendly_name}（{entity_id}）'

        media_entities = {STOP_CONTROL: STOP_CONTROL}
        music_media_entities = {STOP_CONTROL: STOP_CONTROL}
        xiaoai_media_entities = {STOP_CONTROL: STOP_CONTROL}
        xiaodu_media_entities = {STOP_CONTROL: STOP_CONTROL}

        for state in self.hass.states.async_all('media_player'):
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

        data_schema = vol.Schema({
            vol.Optional("calendar_id", default=self._selected(options, calendar_entities, 'calendar_id')): vol.In(calendar_entities),
            vol.Optional("music_id", default=self._selected(options, music_media_entities, 'music_id')): vol.In(music_media_entities),
            vol.Optional("fm_id", default=self._selected(options, media_entities, 'fm_id')): vol.In(media_entities),
            vol.Optional("xiaoai_id", default=self._selected(options, xiaoai_media_entities, 'xiaoai_id')): vol.In(xiaoai_media_entities),
            vol.Optional("xiaodu_id", default=self._selected(options, xiaodu_media_entities, 'xiaodu_id')): vol.In(xiaodu_media_entities),
            # 海尔兜底机器人凭据，留空使用内置默认值
            vol.Optional("haier_user_id", default=options.get('haier_user_id', '')): str,
            vol.Optional("haier_device_id", default=options.get('haier_device_id', '')): str,
        })
        return self.async_show_form(step_id="user", data_schema=data_schema)

    def _selected(self, options, entities, key):
        ''' 已选实体已不存在时回退到「停止控制」，避免表单直接校验失败 '''
        value = options.get(key, STOP_CONTROL)
        return value if value in entities else STOP_CONTROL
