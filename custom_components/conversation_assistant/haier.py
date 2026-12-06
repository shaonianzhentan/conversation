"""海尔机器人语音服务"""
import asyncio
import logging

import aiohttp

from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)

HAIER_URL = 'https://www.haigeek.com/skillcenter/skillPlate/skillTrial'
# 内置默认凭据，仅本模块内部使用，不对外暴露、不进集成选项
DEFAULT_USER_ID = 'd0c6a515-5221-42d3-977e-6d275cec2a70'
DEFAULT_DEVICE_ID = '2c995a8c-bf38-4788-8614-d40b47ba3b05'


async def async_haier_robot(hass, text: str, user_id: str | None = None,
                            device_id: str | None = None) -> dict | None:
    """调用海尔机器人，返回 data 字段。"""
    timeout = aiohttp.ClientTimeout(total=5)
    headers = {'Content-Type': 'application/json'}
    body = {
        'userQuery': text,
        'userId': user_id or DEFAULT_USER_ID,
        'deviceId': device_id or DEFAULT_DEVICE_ID,
    }
    try:
        session = async_get_clientsession(hass)
        async with session.post(url=HAIER_URL, json=body, timeout=timeout) as res:
            if res.status != 200:
                _LOGGER.warning('海尔机器人返回状态码 %s', res.status)
                return None
            result = await res.json(content_type=None)
            _LOGGER.debug(result)
            if isinstance(result, dict) and result.get('retCode') == '00000':
                return result.get('data')
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        _LOGGER.warning('海尔机器人请求失败: %s', err)
    except Exception:  # noqa: BLE001 - 兜底机器人异常不应打断整轮对话
        _LOGGER.debug('海尔机器人异常', exc_info=True)
    return None
