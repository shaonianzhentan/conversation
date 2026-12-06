import asyncio
import logging
from collections import OrderedDict
from urllib.parse import quote

import aiohttp

from homeassistant.components import tts
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback

_LOGGER = logging.getLogger(__name__)
ATTR_SPEAKER = 'speaker'
# 相同文本重复播报很常见，缓存最近若干条音频
CACHE_MAX_SIZE = 64

async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities(
        [
            ConversationTtsEntity(hass, config_entry),
        ]
    )

class ConversationTtsEntity(tts.TextToSpeechEntity):

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry):
        self.hass = hass
        self._attr_name = '语音助手TTS'
        self._attr_unique_id = f"{config_entry.entry_id}-tts"
        self._cache: OrderedDict[tuple[str, str], bytes] = OrderedDict()

    @property
    def default_language(self):
        return "zh-cn"

    @property
    def supported_languages(self):
        return ["zh-cn"]

    @property
    def supported_options(self):
        """Return list of supported options like voice, emotion."""
        return [tts.ATTR_AUDIO_OUTPUT, tts.ATTR_VOICE, ATTR_SPEAKER]

    @property
    def default_options(self):
        """Return a dict include default options."""
        return {tts.ATTR_AUDIO_OUTPUT: "mp3"}

    @callback
    def async_get_supported_voices(self, language: str) -> list[str] | None:
        return [
            tts.Voice(voice_id='默认', name='默认')
        ]

    async def async_get_tts_audio(self, message, language, options):
        if not message:
            return None
        key = (message, language)
        cached = self._cache.get(key)
        if cached is not None:
            # 命中时移到末尾，保持 LRU 顺序
            self._cache.move_to_end(key)
            return 'mp3', cached
        url = f'https://dict.youdao.com/dictvoice?audio={quote(message)}&le=zh'
        _LOGGER.debug(url)
        try:
            session = async_get_clientsession(self.hass)
            async with session.get(
                url, timeout=aiohttp.ClientTimeout(total=10)
            ) as response:
                if response.status != 200:
                    _LOGGER.warning('有道 TTS 返回状态码 %s', response.status)
                    return None
                buffer = await response.read()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            _LOGGER.warning('有道 TTS 请求失败: %s', err)
            return None
        if not buffer:
            return None
        self._cache[key] = buffer
        self._cache.move_to_end(key)
        while len(self._cache) > CACHE_MAX_SIZE:
            self._cache.popitem(last=False)
        return 'mp3', buffer
