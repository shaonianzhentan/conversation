"""统一执行层：把「域 + 动作 + 参数」翻译成服务调用与中文播报。

新增域只需在 domain_table 里加一行；这里只处理参数映射的通用规律。
"""
from __future__ import annotations

import re

from .domain_table import CONTROLLABLE_DOMAINS, caps_of, domain_name

try:  # 老版本或缺模块时降级，不做能力位校验
    from homeassistant.components.cover import CoverEntityFeature as _Cover
except Exception:  # noqa: BLE001
    _Cover = None
try:
    from homeassistant.components.climate import ClimateEntityFeature as _Climate
except Exception:  # noqa: BLE001
    _Climate = None
try:
    from homeassistant.components.fan import FanEntityFeature as _Fan
except Exception:  # noqa: BLE001
    _Fan = None
try:
    from homeassistant.components.media_player import MediaPlayerEntityFeature as _Media
except Exception:  # noqa: BLE001
    _Media = None
try:
    from homeassistant.components.water_heater import WaterHeaterEntityFeature as _Water
except Exception:  # noqa: BLE001
    _Water = None

DEFAULT_STEP = 10


def _attr(state, key, default=None):
    if state is None:
        return default
    return state.attributes.get(key, default)


def _clamp(value, low, high):
    return max(low, min(high, value))


def _supported(state):
    try:
        return int(_attr(state, 'supported_features', 0) or 0)
    except (TypeError, ValueError):
        return 0


def _feature_ok(state, enum, flag):
    if enum is None or not hasattr(enum, flag):
        return True
    return bool(_supported(state) & getattr(enum, flag))


def _pick_color(text):
    ''' 从文本里找灯色（最长颜色词优先），没有返回 None '''
    try:
        from .conversation_assistant import LIGHT_COLORS, LIGHT_COLOR_RE
    except Exception:  # noqa: BLE001
        return None
    found = LIGHT_COLOR_RE.findall(text or '')
    if not found:
        return None
    return found[0], LIGHT_COLORS[found[0]]


def _brightness_pct(state):
    brightness = _attr(state, 'brightness')
    if brightness is None:
        return 100
    try:
        return round(int(brightness) * 100 / 255)
    except (TypeError, ValueError):
        return 100


def _relative(base, params, default=DEFAULT_STEP, low=0, high=100):
    step = params.get('step', default)
    value = params.get('value')
    if value is not None and params.get('absolute'):
        return _clamp(value, low, high)
    return _clamp(base + step, low, high)


def build(domain, action, params, state, text, name):
    """返回 (calls, speech, error)。

    calls: [(service, data), ...]
    speech: 成功播报（不含实体名时的完整句子）
    error: 不支持 / 缺参数的说明
    """
    caps = caps_of(domain)
    if caps is None:
        return [], None, None
    if caps['readonly']:
        return [], None, None

    service = caps['services'].get(action)
    if service is None:
        # 允许 open/close 回落到 on/off
        fallback = {'open': 'on', 'close': 'off'}
        service = caps['services'].get(fallback.get(action, ''))
    if service is None:
        return [], None, f'{name}不支持这个操作'

    data = {'entity_id': state.entity_id}

    # ---------------- light ----------------
    if domain == 'light':
        if action in ('off', 'toggle'):
            return [('light.' + service, data)], f'{name}已关闭' if action == 'off' else f'{name}已切换', None
        brightness = params.get('brightness')
        if brightness is None and params.get('value') is not None:
            brightness = params['value']
        if brightness is None and action in ('increase', 'decrease'):
            current = _brightness_pct(state)
            # 灯本来是关的，「亮一点」直接给个中等亮度，别只给 10%
            if current <= 0 and action == 'increase':
                brightness = 50
            else:
                brightness = _relative(current, params)
        elif brightness is None and params.get('step') is not None:
            brightness = _relative(_brightness_pct(state), params)
        if brightness is not None:
            data['brightness_pct'] = _clamp(int(brightness), 1 if params.get('value') == 1 else 1, 100)
        color = _pick_color(text)
        if color is not None:
            data['color_name'] = color[1]
        if params.get('color_temp') is not None:
            data['color_temp_kelvin'] = int(params['color_temp'])
        parts = []
        if 'brightness_pct' in data:
            parts.append(f'亮度{data["brightness_pct"]}%')
        if color is not None:
            parts.append(f'颜色{color[0]}')
        if 'color_temp_kelvin' in data:
            parts.append('色温已调整')
        if parts:
            return [('light.' + service, data)], f'{name}' + '，'.join(parts), None
        return [('light.' + service, data)], f'{name}已打开', None

    # ---------------- cover / valve ----------------
    if domain in ('cover', 'valve'):
        if action in ('open', 'close', 'stop'):
            return [(f'{domain}.{service}', data)], f'{name}' + {'open': '已打开', 'close': '已关闭', 'stop': '已暂停'}[action], None
        if action in ('set', 'increase', 'decrease'):
            if domain == 'cover' and not _feature_ok(state, _Cover, 'SET_POSITION'):
                return [], None, f'{name}不支持调位置'
            position = params.get('position')
            if position is None:
                position = params.get('value')
            if position is None and action in ('increase', 'decrease'):
                current = _attr(state, 'current_position', 0) or 0
                position = _relative(int(current), params, high=100)
            if position is None:
                return [], None, f'{name}要开多少？'
            position = _clamp(int(position), 0, 100)
            svc = 'set_cover_position' if domain == 'cover' else 'set_valve_position'
            return [(f'{domain}.{svc}', {**data, 'position': position})], f'{name}开到{position}%', None
        return [], None, f'{name}不支持这个操作'

    # ---------------- climate ----------------
    if domain == 'climate':
        if action in ('off', 'on'):
            return [('climate.' + service, data)], f'{name}已{"关闭" if action == "off" else "打开"}', None
        calls = []
        parts = []
        if params.get('mode'):
            calls.append(('climate.set_hvac_mode', {**data, 'hvac_mode': params['mode']}))
            parts.append(f'模式{params["mode"]}')
        temperature = params.get('temperature')
        if temperature is None and params.get('value') is not None:
            temperature = params['value']
        if temperature is not None:
            if not _feature_ok(state, _Climate, 'TARGET_TEMPERATURE'):
                return [], None, f'{name}不支持调温度'
            calls.append(('climate.set_temperature', {**data, 'temperature': float(temperature)}))
            parts.append(f'温度{temperature}度')
        if params.get('humidity') is not None:
            if not _feature_ok(state, _Climate, 'TARGET_HUMIDITY'):
                return [], None, f'{name}不支持调湿度'
            humidity = _clamp(int(params['humidity']), 0, 100)
            calls.append(('climate.set_humidity', {**data, 'humidity': humidity}))
            parts.append(f'湿度{humidity}%')
        if params.get('fan_mode'):
            calls.append(('climate.set_fan_mode', {**data, 'fan_mode': params['fan_mode']}))
            parts.append('风速已调整')
        if params.get('swing_mode'):
            calls.append(('climate.set_swing_mode', {**data, 'swing_mode': params['swing_mode']}))
            parts.append('摆风已调整')
        if calls:
            return calls, f'{name}' + '，'.join(parts), None
        return [], None, f'{name}要设成什么？'

    # ---------------- fan ----------------
    if domain == 'fan':
        if action == 'off':
            return [('fan.turn_off', data)], f'{name}已关闭', None
        if action == 'on' and not params.get('percentage') and params.get('value') is None:
            if params.get('swing_mode'):
                return [('fan.oscillate', {**data, 'oscillating': True})], f'{name}开始摇头', None
            return [('fan.turn_on', data)], f'{name}已打开', None
        percentage = params.get('percentage') or params.get('value')
        if percentage is None and action in ('increase', 'decrease'):
            current = _attr(state, 'percentage', 0) or 0
            percentage = _relative(int(current), params, high=100)
        if percentage is not None:
            percentage = _clamp(int(percentage), 1, 100)
            return [('fan.set_percentage', {**data, 'percentage': percentage})], f'{name}风速{percentage}%', None
        return [('fan.turn_on', data)], f'{name}已打开', None

    # ---------------- humidifier ----------------
    if domain == 'humidifier':
        if action == 'off':
            return [('humidifier.turn_off', data)], f'{name}已关闭', None
        if params.get('humidity') is not None:
            humidity = _clamp(int(params['humidity']), 0, 100)
            return [('humidifier.set_humidity', {**data, 'humidity': humidity})], f'{name}湿度{humidity}%', None
        return [('humidifier.turn_on', data)], f'{name}已打开', None

    # ---------------- water_heater ----------------
    if domain == 'water_heater':
        if action == 'off':
            return [('water_heater.turn_off', data)], f'{name}已关闭', None
        temperature = params.get('temperature') or params.get('value')
        if temperature is not None:
            return [('water_heater.set_temperature', {**data, 'temperature': float(temperature)})], f'{name}设为{temperature}度', None
        return [('water_heater.turn_on', data)], f'{name}已打开', None

    # ---------------- media_player ----------------
    if domain == 'media_player':
        if action in ('play', 'pause', 'stop', 'prev', 'next'):
            speech = {'play': '播放', 'pause': '暂停', 'stop': '停止',
                      'prev': '上一首', 'next': '下一首'}[action]
            return [(f'media_player.{service}', data)], f'{name}{speech}', None
        if action == 'mute':
            return [('media_player.volume_mute', {**data, 'is_volume_muted': True})], f'{name}已静音', None
        if action in ('increase', 'decrease'):
            return [(f'media_player.{service}', data)], f'{name}音量已{"增大" if action == "increase" else "减小"}', None
        volume = params.get('volume')
        if volume is None:
            volume = params.get('value')
        if volume is None and params.get('number') is not None:
            volume = params['number']
        if volume is not None:
            volume = _clamp(int(volume), 0, 100)
            return [('media_player.volume_set', {**data, 'volume_level': round(volume / 100, 2)})], f'{name}音量{volume}%', None
        if params.get('source'):
            return [('media_player.select_source', {**data, 'source': params['source']})], f'{name}已切到{params["source"]}', None
        if params.get('repeat'):
            return [('media_player.repeat_set', {**data, 'repeat': params['repeat']})], f'{name}播放模式已切换', None
        if params.get('shuffle') is not None:
            return [('media_player.shuffle_set', {**data, 'shuffle': bool(params['shuffle'])})], f'{name}随机播放已{"开启" if params["shuffle"] else "关闭"}', None
        return [], None, f'{name}要做什么？'

    # ---------------- 通用开关类 ----------------
    if domain in ('switch', 'input_boolean', 'siren', 'remote', 'automation', 'script',
                  'scene', 'button', 'input_button'):
        if action == 'press' and domain in ('button', 'input_button'):
            return [(f'{domain}.press', data)], f'{name}已按下', None
        if action == 'trigger':
            return [(f'{domain}.trigger', data)], f'{name}已触发', None
        if action in ('run', 'activate'):
            return [(f'{domain}.{service}', data)], f'{name}已执行', None
        if action == 'on':
            return [(f'{domain}.{service}', data)], f'{name}已打开', None
        if action == 'off':
            return [(f'{domain}.{service}', data)], f'{name}已关闭', None
        if action == 'toggle':
            return [(f'{domain}.{service}', data)], f'{name}已切换', None
        return [], None, f'{name}不支持这个操作'

    # ---------------- 吸尘器 / 割草机 ----------------
    if domain in ('vacuum', 'lawn_mower'):
        speech = {'start': '已开始', 'pause': '已暂停', 'stop': '已停止',
                  'dock': '已回充', 'locate': '正在响铃定位'}.get(action)
        if speech:
            return [(f'{domain}.{service}', data)], f'{name}{speech}', None
        return [], None, f'{name}不支持这个操作'

    # ---------------- 门锁 / 警报 ----------------
    if domain == 'lock':
        if action in ('lock', 'unlock'):
            return [('lock.' + service, data)], f'{name}已{"上锁" if action == "lock" else "解锁"}', None
        if action == 'on':
            return [('lock.lock', data)], f'{name}已上锁', None
        if action == 'off':
            return [('lock.unlock', data)], f'{name}已解锁', None

    if domain == 'alarm_control_panel':
        if action == 'on':
            return [('alarm_control_panel.alarm_arm_away', data)], f'{name}已离家布防', None
        if action == 'off':
            return [('alarm_control_panel.alarm_disarm', data)], f'{name}已撤防', None

    # ---------------- 数值 / 选项 / 文本 ----------------
    if domain in ('number', 'input_number'):
        value = params.get('number')
        if value is None:
            value = params.get('value')
        if value is None and action in ('increase', 'decrease'):
            current = _attr(state, 'value', 0) or 0
            value = _relative(int(current), params)
        if value is None:
            return [], None, f'{name}要设成多少？'
        low = _attr(state, 'min', 0)
        high = _attr(state, 'max', 100)
        try:
            value = _clamp(float(value), float(low), float(high))
        except (TypeError, ValueError):
            pass
        return [(f'{domain}.set_value', {**data, 'value': value})], f'{name}已设为{value}', None

    if domain == 'counter':
        if action == 'increase':
            return [('counter.increment', data)], f'{name}已加一', None
        if action == 'decrease':
            return [('counter.decrement', data)], f'{name}已减一', None
        if action in ('reset', 'off'):
            return [('counter.reset', data)], f'{name}已清零', None
        value = params.get('number') or params.get('value')
        if value is not None:
            return [('counter.set_value', {**data, 'value': value})], f'{name}已设为{value}', None

    if domain in ('select', 'input_select'):
        option = params.get('option')
        if option is None:
            options = _attr(state, 'options', []) or []
            for item in options:
                if str(item) in text:
                    option = item
                    break
        if option is None:
            options = _attr(state, 'options', []) or []
            if options:
                return [], None, f'{name}可选：' + '、'.join(map(str, options[:5]))
            return [], None, f'{name}没有可选值'
        return [(f'{domain}.select_option', {**data, 'option': option})], f'{name}已切到{option}', None

    if domain in ('text', 'input_text'):
        match = re.search(r'(?:写|填|输入)(.+)$', text)
        value = match.group(1).strip() if match else ''
        if not value:
            return [], None, f'要给{name}写什么？'
        return [(f'{domain}.set_value', {**data, 'value': value})], f'{name}已写入', None

    if domain == 'timer':
        if action in ('pause',):
            return [('timer.pause', data)], f'{name}已暂停', None
        if action in ('cancel', 'off'):
            return [('timer.cancel', data)], f'{name}已取消', None
        duration = params.get('duration')
        if duration:
            return [('timer.start', {**data, 'duration': duration})], f'{name}已开始计时', None
        return [('timer.start', data)], f'{name}已开始', None

    if domain == 'input_datetime':
        value = params.get('time') or params.get('datetime')
        if value is None:
            return [], None, '要设成几点？'
        return [('input_datetime.set_datetime', {**data, 'time': value})], f'{name}已设置', None

    return [], None, None


def expand_domain_targets(states, domains, allowed_ids=None):
    ''' 批量目标：按域集合或可控制域全集挑实体 '''
    result = []
    for state in states:
        domain = state.entity_id.split('.')[0]
        if domains:
            if domain not in domains:
                continue
        elif domain not in CONTROLLABLE_DOMAINS:
            continue
        if allowed_ids is not None and state.entity_id not in allowed_ids:
            continue
        result.append(state)
    return result
