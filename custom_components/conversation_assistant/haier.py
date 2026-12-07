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

# 首次请求要建 TLS 连接，网络差的 HA 主机 5 秒容易踩超时；给两次机会
HAIER_TIMEOUT = 10
HAIER_RETRIES = 1


async def async_haier_robot(hass, text: str, user_id: str | None = None,
                            device_id: str | None = None) -> dict | None:
    """调用海尔机器人，返回 data 字段。"""
    headers = {'Content-Type': 'application/json'}
    body = {
        'userQuery': text,
        'userId': user_id or DEFAULT_USER_ID,
        'deviceId': device_id or DEFAULT_DEVICE_ID,
    }
    timeout = aiohttp.ClientTimeout(total=HAIER_TIMEOUT)
    session = async_get_clientsession(hass)
    last_error = None
    for attempt in range(HAIER_RETRIES + 1):
        try:
            async with session.post(url=HAIER_URL, json=body, headers=headers,
                                    timeout=timeout) as res:
                if res.status != 200:
                    _LOGGER.warning('海尔机器人返回状态码 %s（第 %s 次）',
                                    res.status, attempt + 1)
                    last_error = f'HTTP {res.status}'
                    continue
                result = await res.json(content_type=None)
                _LOGGER.debug(result)
                if isinstance(result, dict) and result.get('retCode') == '00000':
                    return result.get('data')
                # 接口 200 但业务码不对：把返回内容记下来，方便排查是凭据还是额度问题
                _LOGGER.warning('海尔机器人业务码异常（第 %s 次）：%s',
                                attempt + 1, result)
                last_error = str(result)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            last_error = f'{type(err).__name__}: {err}'
            _LOGGER.warning('海尔机器人请求失败（第 %s 次）: %s',
                            attempt + 1, last_error)
        except Exception as err:  # noqa: BLE001 - 兜底机器人异常不应打断整轮对话
            last_error = f'{type(err).__name__}: {err}'
            _LOGGER.warning('海尔机器人异常（第 %s 次）: %s',
                            attempt + 1, last_error, exc_info=True)
        if attempt < HAIER_RETRIES:
            await asyncio.sleep(0.5)
    _LOGGER.warning('海尔机器人最终失败: %s', last_error)
    return None
