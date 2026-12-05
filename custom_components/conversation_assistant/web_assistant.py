"""网页助手客户端。

通过同机运行的「浏览器凭据库」加载项，把豆包 / 元宝的网页会话当成对话引擎：
- 只发 HTTP 请求，不碰站点的签名与请求头
- 会话键用 HA 的 conversation_id，交给加载项映射成标签页
- 任何一步失败都抛异常，由调用方回退到内置兜底
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator

from aiohttp import ClientError, ClientTimeout

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)

PROVIDER_SITES = {
    'doubao': {'name': '豆包', 'domain': 'doubao.com'},
    'yuanbao': {'name': '元宝', 'domain': 'yuanbao.tencent.com'},
}

DEFAULT_PROMPTS = {
    'voice': (
        '你是家里的语音助手，回答会被直接读出来给人听。规矩：'
        '一、先给结论，再补一句原因，总共不超过两句话、60 个字。'
        '二、只输出纯口语：不用 Markdown、标题、表格、代码块、链接、表情符号，'
        '不说“首先、其次、综上所述”这类书面词。'
        '三、数字、时间、温度用口语写法，例如“二十六度”“三点半”。'
        '四、不知道就说“这个我不清楚”，不要编；无法确认实时信息时直说查不到。'
        '五、你不能控制家里的设备，遇到开关灯、调空调、查传感器这类请求，'
        '回答“这个要在 Home Assistant 里操作”。'
        '六、最多反问一个问题。'
    ),
    'screen': (
        '你是家里的助手，回答会显示在屏幕上给人看。规矩：'
        '一、先给结论，最多五行，每行一句短句。'
        '二、不用 Markdown、标题、表格、代码块、链接、表情符号。'
        '三、数字、时间、温度用口语写法。'
        '四、不知道就说“这个我不清楚”，不要编。'
        '五、你不能控制家里的设备，遇到开关灯、调空调、查传感器这类请求，'
        '回答“这个要在 Home Assistant 里操作”。'
        '六、最多反问一个问题。'
    ),
}

PROBE_TIMEOUT = 6
CHAT_TIMEOUT = 45


class VaultUnreachable(Exception):
    """加载项没装、没启动，或者端口不对。"""


class VaultNotLoggedIn(Exception):
    """加载项正常，但对应站点没有登录态。"""


class WebAssistantError(Exception):
    """对话过程中的其它失败。"""


class WebAssistant:
    """浏览器凭据库加载项的 HTTP 客户端。"""

    def __init__(self, hass: HomeAssistant, port: int = 8765) -> None:
        self.hass = hass
        self.port = int(port or 8765)
        self.base_url = f'http://127.0.0.1:{self.port}'

    def _session(self):
        return async_get_clientsession(self.hass)

    @staticmethod
    def site_info(provider: str) -> dict:
        return PROVIDER_SITES.get(provider, {})

    async def async_health(self) -> dict:
        """探测加载项是否可达。"""
        try:
            async with self._session().get(
                f'{self.base_url}/api/health',
                timeout=ClientTimeout(total=PROBE_TIMEOUT),
            ) as response:
                if response.status != 200:
                    raise VaultUnreachable(f'加载项返回 HTTP {response.status}')
                return await response.json(content_type=None)
        except VaultUnreachable:
            raise
        except (ClientError, asyncio.TimeoutError) as err:
            raise VaultUnreachable(f'连不上加载项：{err}') from err

    async def async_login_state(self, provider: str):
        """返回 True / False / None（None 表示加载项没法判断）。"""
        info = self.site_info(provider)
        domain = info.get('domain')
        if not domain:
            raise VaultNotLoggedIn(f'未知的网页助手：{provider}')
        try:
            async with self._session().get(
                f'{self.base_url}/api/check',
                params={'domain': domain},
                timeout=ClientTimeout(total=PROBE_TIMEOUT),
            ) as response:
                if response.status != 200:
                    raise VaultUnreachable(f'登录态查询失败：HTTP {response.status}')
                data = await response.json(content_type=None)
                return data.get('logged_in')
        except VaultUnreachable:
            raise
        except (ClientError, asyncio.TimeoutError) as err:
            raise VaultUnreachable(f'连不上加载项：{err}') from err

    async def async_validate(self, provider: str) -> None:
        """配置页用：加载项在 + 站点已登录，两项都过才算通过。"""
        await self.async_health()
        state = await self.async_login_state(provider)
        if state is not True:
            raise VaultNotLoggedIn(self.site_info(provider).get('name') or provider)

    async def async_chat(
        self,
        provider: str,
        conversation_id: str | None,
        text: str,
        prompt: str = '',
        timeout: int = CHAT_TIMEOUT,
    ) -> str:
        """发一条消息，等加载项把整段回复拿回来。"""
        await self.async_health()
        payload = {
            'site': provider,
            'conversation_id': conversation_id or 'default',
            'text': text,
            'prompt': prompt or '',
            'timeout': int(timeout),
        }
        try:
            async with self._session().post(
                f'{self.base_url}/api/assistant/chat',
                json=payload,
                timeout=ClientTimeout(total=timeout + 10),
            ) as response:
                data = await response.json(content_type=None)
                if response.status != 200 or not data.get('ok'):
                    raise WebAssistantError(str(data.get('error') or f'HTTP {response.status}'))
                reply = str(data.get('reply') or '').strip()
                if not reply:
                    raise WebAssistantError('网页助手返回了空内容')
                _LOGGER.debug('网页助手回复 %s 字（%s）', len(reply), provider)
                return reply
        except WebAssistantError:
            raise
        except (ClientError, asyncio.TimeoutError) as err:
            raise WebAssistantError(f'请求加载项失败：{err}') from err

    async def async_chat_stream(
        self,
        provider: str,
        conversation_id: str | None,
        text: str,
        prompt: str = '',
        timeout: int = CHAT_TIMEOUT,
    ) -> AsyncGenerator[str, None]:
        """流式对话：逐段 yield 增量文本，用完即止。"""
        await self.async_health()
        payload = {
            'site': provider,
            'conversation_id': conversation_id or 'default',
            'text': text,
            'prompt': prompt or '',
            'timeout': int(timeout),
            'stream': True,
        }
        try:
            async with self._session().post(
                f'{self.base_url}/api/assistant/chat',
                json=payload,
                timeout=ClientTimeout(total=None, sock_read=timeout + 10),
            ) as response:
                if response.status != 200:
                    body = await response.text()
                    raise WebAssistantError(f'HTTP {response.status}: {body[:200]}')
                event = ''
                while True:
                    raw = await response.content.readline()
                    if not raw:
                        break
                    line = raw.decode('utf-8', 'ignore').strip()
                    if not line:
                        event = ''
                        continue
                    if line.startswith(':'):
                        # SSE 心跳
                        continue
                    if line.startswith('event:'):
                        event = line[6:].strip()
                        continue
                    if not line.startswith('data:'):
                        continue
                    try:
                        data = json.loads(line[5:].strip() or '{}')
                    except ValueError:
                        continue
                    if event == 'delta':
                        chunk = str(data.get('text') or '')
                        if chunk:
                            yield chunk
                    elif event == 'done':
                        return
                    elif event == 'error':
                        raise WebAssistantError(str(data.get('error') or '网页助手流式失败'))
        except WebAssistantError:
            raise
        except (ClientError, asyncio.TimeoutError) as err:
            raise WebAssistantError(f'请求加载项失败：{err}') from err
