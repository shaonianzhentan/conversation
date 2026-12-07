import inspect
import logging
import re

from homeassistant.helpers import intent, template

from .device_control import _brightness_pct as brightness_pct
from .device_control import build, expand_domain_targets
from .domain_table import DOMAIN_ALIAS, DOMAIN_CAPS, caps_of, domain_by_alias
from .haier import async_haier_robot
from .intent_parser import is_query, parse
from .normalizer import normalize
from .semantic import Semantic

_LOGGER = logging.getLogger(__name__)

# 只读域：查询可以，绝不下发服务
READONLY_DOMAINS = {name for name, caps in DOMAIN_CAPS.items() if caps['readonly']}
# 天气意图关键词（命中即走天气播报，不看实体名）
WEATHER_WORDS = (
    '天气', '气温', '下雨', '下雪', '刮风', '风力', '雾霾',
    '紫外线', '空气质量', '带伞', '穿什么', '冷不冷', '热不热', '湿度',
)
# 隐含意图（「屋里太暗了」→ 开灯）默认开启，改 False 可整体关掉
IMPLIED_INTENT = True
# 抱怨式表达：不当成「调亮度/调温」，交给隐含意图
COMPLAINT_WORDS = (
    '太暗', '好暗', '有点暗', '太黑', '好黑', '有点黑',
    '太冷', '好冷', '有点冷', '太热', '好热', '有点热',
)

# 天气状态翻译
WEATHER_STATE = {
    'clear-night': '晴朗的夜晚',
    'cloudy': '多云',
    'exceptional': '异常',
    'fog': '雾',
    'hail': '冰雹',
    'lightning': '打雷闪电',
    'lightning-rainy': '雷阵雨',
    'partlycloudy': '局部多云',
    'pouring': '倾盆大雨',
    'rainy': '雨',
    'snowy': '雪',
    'snowy-rainy': '雨夹雪',
    'sunny': '晴',
    'windy': '有风',
    'windy-variant': '很大风'
}

# 灯光颜色映射
LIGHT_COLORS = {
    '主题色': 'homeassistant',
    '爱丽丝蓝': 'aliceblue',
    '古董白': 'antiquewhite',
    '浅绿色': 'aqua',
    '碧绿': 'aquamarine',
    '青白色': 'azure',
    '米色': 'beige',
    '陶坯黄': 'bisque',
    '杏仁白': 'blanchedalmond',
    '蓝色': 'blue',
    '蓝紫色': 'blueviolet',
    '棕色': 'brown',
    '硬木褐': 'burlywood',
    '军服蓝': 'cadetblue',
    '查特酒绿': 'chartreuse',
    '巧克力色': 'chocolate',
    '珊瑚红': 'coral',
    '矢车菊蓝': 'cornflowerblue',
    '玉米穗黄': 'cornsilk',
    '绯红': 'crimson',
    '青色': 'cyan',
    '深蓝色': 'darkblue',
    '深青色': 'darkcyan',
    '深金菊黄': 'darkgoldenrod',
    '深灰色': 'darkgray',
    '墨绿色': 'darkgreen',
    '黑灰色': 'darkgrey',
    '深卡其色': 'darkkhaki',
    '深品红': 'darkmagenta',
    '深橄榄绿': 'darkolivegreen',
    '深橙': 'darkorange',
    '深洋兰紫': 'darkorchid',
    '深红色': 'darkred',
    '深鲑红': 'darksalmon',
    '深海藻绿': 'darkseagreen',
    '深岩蓝': 'darkslateblue',
    '深岩灰': 'darkslategray',
    '暗岩灰': 'darkslategrey',
    '深松石绿': 'darkturquoise',
    '深紫罗兰': 'darkviolet',
    '深粉色': 'deeppink',
    '深天蓝': 'deepskyblue',
    '昏灰': 'dimgray',
    '浅灰': 'dimgrey',
    '湖蓝': 'dodgerblue',
    '火砖红': 'firebrick',
    '花卉白': 'floralwhite',
    '森林绿': 'forestgreen',
    '紫红色': 'fuchsia',
    '庚氏灰': 'gainsboro',
    '幽灵白': 'ghostwhite',
    '金色': 'gold',
    '金菊黄': 'goldenrod',
    '灰色': 'gray',
    '绿色': 'green',
    '黄绿色': 'greenyellow',
    '灰白色': 'grey',
    '蜜瓜绿': 'honeydew',
    '艳粉': 'hotpink',
    '印度红': 'indianred',
    '靛蓝': 'indigo',
    '象牙白': 'ivory',
    '卡其色': 'khaki',
    '薰衣草紫': 'lavender',
    '薰衣草红': 'lavenderblush',
    '草坪绿': 'lawngreen',
    '柠檬绸黄': 'lemonchiffon',
    '浅蓝': 'lightblue',
    '浅珊瑚红': 'lightcoral',
    '浅青': 'lightcyan',
    '浅金菊黄': 'lightgoldenrodyellow',
    '亮灰': 'lightgray',
    '浅绿': 'lightgreen',
    '浅灰': 'lightgrey',
    '浅粉': 'lightpink',
    '浅肉色': 'lightsalmon',
    '浅海藻绿': 'lightseagreen',
    '浅天蓝': 'lightskyblue',
    '浅板岩灰色': 'lightslategray',
    '浅板岩灰白色': 'lightslategrey',
    '亮钢蓝': 'lightsteelblue',
    '浅黄色': 'lightyellow',
    '石灰': 'lime',
    '石灰绿': 'limegreen',
    '亚麻布': 'linen',
    '洋红': 'magenta',
    '褐红色': 'maroon',
    '橄榄色': 'olive',
    '橙色': 'orange',
    '粉色': 'pink',
    '紫色': 'purple',
    '红色': 'red',
    '银色': 'silver',
    '天蓝色': 'skyblue',
    '白色': 'white',
    '黄色': 'yellow',
}

# 颜色词按长度倒序，避免「深蓝色」被「蓝色」抢先命中
LIGHT_COLOR_PATTERN = '|'.join(
    sorted(LIGHT_COLORS.keys(), key=len, reverse=True))

# 回复时把英文 domain 换成中文说法，避免念出「打开 light 客厅灯」
DOMAIN_NAMES = {
    'light': '灯',
    'switch': '开关',
    'cover': '窗帘',
    'lock': '门锁',
    'fan': '风扇',
    'climate': '空调',
    'media_player': '播放器',
    'vacuum': '扫地机',
    'scene': '场景',
    'script': '脚本',
    'automation': '自动化',
    'input_button': '按钮',
    'button': '按钮',
    'input_boolean': '开关',
    'humidifier': '加湿器',
    'water_heater': '热水器',
    'camera': '摄像头',
    'alarm_control_panel': '警报',
    'weather': '天气',
    'calendar': '日历',
    'sensor': '传感器',
    'binary_sensor': '传感器',
}

# 语音播报长度上限，超出时在标点处截断
MAX_SPEECH_LENGTH = 160
# 状态查询类回复可以长一些（多实体列表）
MAX_SPEECH_STATUS_LENGTH = 300
# 天气预报最多念几天
MAX_FORECAST_DAYS = 2

FOLLOW_UP_LIGHT_UP = ('再亮一点', '亮一点', '再亮一些', '亮一些')
FOLLOW_UP_LIGHT_DOWN = ('再暗一点', '暗一点', '再暗一些', '暗一些')
FOLLOW_UP_OFF = ('关掉', '关掉它', '关了吧', '关闭', '关一下')
FOLLOW_UP_VOLUME_UP = ('再大声点', '大声点', '声音大点', '大点声', '再大点声')
FOLLOW_UP_VOLUME_DOWN = ('再小声点', '小声点', '声音小点', '小点声', '再小点声')

# 批量指令：「打开所有灯」「关闭客厅全部开关」
BATCH_WORDS = ('所有', '全部', '全都', '全屋')
BATCH_KEYWORDS = {
    '灯': 'light',
    '照明': 'light',
    '开关': 'switch',
    '插座': 'switch',
    '窗帘': 'cover',
    '风扇': 'fan',
    '空调': 'climate',
}
# 不带具体名词时，默认只批量控制这些可开关的域
CONTROLLABLE_DOMAINS = (
    'light', 'switch', 'fan', 'cover', 'climate',
    'media_player', 'input_boolean', 'humidifier', 'water_heater',
)

NUMBER_RE = re.compile(r'\d+')
PERCENT_RE = re.compile(r'(\d+)\s*%')
TRACK_RE = re.compile(r'(上|下)(一|1)(曲|首|个)')
LIGHT_COLOR_RE = re.compile(LIGHT_COLOR_PATTERN)
VOLUME_DOWN_RE = re.compile('|'.join((
    r'声音小点', r'小点声音', r'小一点声音', r'声音小一点',
    r'音量减少', r'减少音量', r'音量调低', r'调低音量', r'小点声',
)))
VOLUME_UP_RE = re.compile('|'.join((
    r'声音大点', r'大点声音', r'大一点声音', r'声音大一点',
    r'音量增加', r'增加音量', r'音量调高', r'调高音量', r'大点声',
)))


def number_after(text, keywords):
    ''' 取关键词之后出现的第一个数字 '''
    for keyword in keywords:
        index = text.find(keyword)
        if index >= 0:
            match = NUMBER_RE.search(text[index + len(keyword):])
            if match is not None:
                return int(match.group())
    return None


def domain_name(domain):
    ''' 域名的中文说法 '''
    return DOMAIN_NAMES.get(domain, domain)


def common_area_word(areas):
    ''' 多区域句子里共用的设备词，如「客厅和卧室的灯」里的「灯」 '''
    for area in areas:
        words = area.get('area_words')
        if words and len(words) > 2 and words[2]:
            return words[2].strip('的 ')
    return None


def alias_word(text):
    ''' 句子里出现的域中文别名（「灯」「开关」「窗帘」），长词优先 '''
    if not text:
        return None
    for word in sorted(DOMAIN_ALIAS, key=len, reverse=True):
        if word in text:
            return word
    return None


def map_action(domain, action, text, params):
    ''' 把通用动作映射成某个域的说法 '''
    if action is None:
        return None
    if domain in ('cover', 'valve'):
        if action == 'on':
            return 'open'
        if action == 'off':
            return 'close'
    if domain in ('button', 'input_button') and action in ('on', 'off', 'press'):
        return 'press'
    if domain == 'scene' and action in ('on', 'off', 'activate'):
        return 'activate'
    if domain == 'script':
        if action in ('on', 'run', 'activate'):
            return 'run'
        if action == 'off':
            return 'off'
    if domain == 'automation' and action == 'on' and '触发' in (text or ''):
        return 'trigger'
    if domain == 'lock':
        if '锁上' in (text or '') or '上锁' in (text or ''):
            return 'lock'
        if action == 'on':
            return 'unlock'
        if action == 'off':
            return 'lock'
    if domain == 'alarm_control_panel':
        if '在家' in (text or ''):
            return 'arm_home'
        if '离家' in (text or ''):
            return 'arm_away'
        if '夜间' in (text or ''):
            return 'arm_night'
        if '撤防' in (text or '') or action == 'off':
            return 'disarm'
        if action == 'on':
            return 'arm_away'
    if domain == 'vacuum' and action in ('on', 'start', 'play'):
        return 'start'
    if domain == 'lawn_mower' and action in ('on', 'start'):
        return 'start'
    if domain == 'timer':
        if action in ('on', 'start', 'set'):
            return 'start'
        if action in ('off', 'stop'):
            return 'cancel'
    if domain in ('select', 'input_select') and action in ('on', 'off', 'toggle', 'set'):
        return 'set'
    if domain in ('text', 'input_text') and action in ('on', 'set'):
        return 'set'
    if domain in ('number', 'input_number') and action in ('on', 'set'):
        return 'set'
    if domain == 'counter' and action in ('on', 'set'):
        return 'set'
    return action


class ConversationAssistant():

    def __init__(self, hass, entry):

        self.id = entry.entry_id
        self.entry = entry
        self.hass = hass
        self.semantic = Semantic(hass)
        self._last_entities = []
        self._last_action = None
        self._pending = None

    # 记录本轮实际控制的实体，用于「再亮一点」「关掉它」这类追问
    def remember_entities(self, entities=None):
        items = []
        for entity in (entities if entities is not None else self.semantic.entities):
            entity_id = entity.get('entity_id') or entity.get('id')
            if entity_id is None:
                continue
            items.append({
                'id': entity_id,
                'name': entity.get('entity_name') or entity.get('name') or entity_id,
                'domain': entity.get('domain') or entity_id.split('.')[0],
            })
        self._last_entities = items

    # Voice service processing
    async def async_process(self, text):
        normalized = normalize(text)
        if normalized.cancel:
            self._pending = None
            return self.intent_result('好，那就不动了')
        if normalized.negated:
            self._pending = None
            return self.intent_result('好的，这次不动它')
        if normalized.correction:
            text = normalized.correction
        elif normalized.text:
            text = normalized.text
        if not text:
            return self.intent_result('没有接收到控制命令')

        intent = parse(text, normalized)

        # 有等待确认的动作时，只有「确认」才执行
        if self._pending is not None:
            if intent.confirm:
                return self._run_pending()
            self._pending = None

        # update cache data
        result = await self.semantic.update(text)
        if result is not None:
            # 域名匹配
            if result[0] == 0:
                entities = self.semantic.get_entities_by_domain(result[1])
                extra_data = {
                    'entities': list(map(lambda state: {
                        'id': state.entity_id,
                        'name': state.attributes.get('friendly_name'),
                        'state': state.state
                      }, entities))
                }
                return self.intent_result(await self.template(
                    '{% for state in states.' + result[1] + ''' -%}【{{ state.name }} - {{ state.state }}】
{% endfor %} '''), extra_data)

        # 精确匹配
        result = await self.semantic.find_entity_name(text)
        if result is not None:
            if isinstance(result, dict):
                # 匹配到单个实体
                entity_id = result.get('entity_id')
                entity_name = result.get('entity_name')
                domain = result.get('domain')
                if domain == 'script':
                    # reg match
                    slots = result.get('slots', {})
                    self.call_service('script.turn_on', {
                        'entity_id': entity_id,
                        'variables': slots,
                    })
                    var_list = []
                    for key in slots:
                        var_list.append(
                            '{% set ' + key + '="' + slots[key] + '" %}')
                    var_str = ''.join(var_list)

                    # 额外数据
                    extra_data = result.get('extra_data')
                    if extra_data is not None:
                        if isinstance(extra_data, dict):

                            url = extra_data.get('url')
                            if url is not None:
                                extra_data['url'] = (
                                    await self.template(var_str + url)).strip()

                            picurl = extra_data.get('picurl')
                            if picurl is not None:
                                extra_data['picurl'] = (
                                    await self.template(var_str + picurl)).strip()

                    # customze reply
                    reply = result.get('reply')
                    if reply is not None:
                        return self.intent_result(
                            (await self.template(var_str + reply)).strip(),
                            extra_data)
                    # default reply
                    return self.intent_result(f'执行脚本：{entity_name or entity_id}', extra_data)
            elif isinstance(result, list):
                # 匹配到多个实体
                entities = []
                result_message = []
                for item in result:
                    entity_id = item.get('entity_id')
                    entity_name = item.get('entity_name')
                    domain = item.get('domain')
                    entity_state = item.get('state', '')
                    entities.append({
                        'id': entity_id,
                        'name': entity_name,
                        'state': entity_state
                    })

                    if domain == 'weather' and entity_state != 'unavailable':
                        ''' 天气 '''
                        state = self.hass.states.get(entity_id)
                        if state is None:
                            continue
                        attributes = state.attributes
                        unit = attributes.get('temperature_unit') or ''
                        message = (
                            f'今天天气{WEATHER_STATE.get(state.state, state.state)}，'
                            f'温度{attributes.get("temperature")} {unit}')
                        humidity = attributes.get('humidity')
                        if humidity is not None:
                            message += f'，湿度{humidity} %'
                        result_message.append(message)

                        forecast = await self.async_forecast(entity_id, attributes)
                        for index, item in enumerate(forecast):
                            date = item.get('datetime', '')
                            if index == 0:
                                date = '明天'
                            elif index == 1:
                                date = '后天'
                            else:
                                date = date[:10]

                            condition = item.get('condition')
                            temperature = item.get('temperature')
                            templow = item.get('templow')
                            result_message.append(
                                f'{date}天气{WEATHER_STATE.get(condition, condition)}，最高温度{temperature} {unit}，最低温度{templow} {unit}')
                    elif ['input_button', 'button'].count(domain) > 0 and entity_name == text:
                        # 完全匹配时点击按钮
                        self.call_service_entity(f'{domain}.press', entity_id)
                        return self.intent_result(
                            f'点击{entity_name}按钮', {'entities': entities})
                    elif domain == 'calendar' and entity_name == text:
                        ''' 日历 '''
                        state = self.hass.states.get(entity_id)
                        if state is None:
                            continue
                        attributes = state.attributes
                        message = attributes.get('message')
                        if message is not None:
                            description = attributes.get('description')
                            start_time = attributes.get('start_time')
                            end_time = attributes.get('end_time')
                            result_message.append(f'事件：{message}；')
                            result_message.append(f'开始时间：{start_time}；')
                            result_message.append(f'结束时间：{end_time}；')
                            result_message.append(f'描述：{description}；')
                        else:
                            result_message.append('近期没有需要提醒的事件')
                        break
                    else:
                        unit = item.get('unit') or ''
                        result_message.append(
                            f'{entity_name}：{entity_state} {unit}'.strip())

                return self.intent_result('\r\n'.join(result_message), {'entities': entities})

        # 统一设备控制（实体 / 区域 / 批量 / 参数）
        result = await self.device_match(text, intent, normalized)
        if result is not None:
            return result

        # 追问：「再亮一点」「关掉它」「声音大点」
        result = await self.follow_up_match(text, intent, normalized)
        if result is not None:
            return self.intent_result(result)

        # 天气
        result = await self.weather_match(text)
        if result is not None:
            return self.intent_result(result)

        # 只读查询
        result = await self.query_match(text)
        if result is not None:
            return self.intent_result(result)

        # 隐含意图：「屋里太暗了」「有点冷」
        result = await self.implied_match(text)
        if result is not None:
            return self.intent_result(result)

        # Call chat robot
        message = await self.chat_robot(text)
        return self.intent_result(message)

    async def async_forecast(self, entity_id, attributes):
        ''' 获取天气预报：优先走 weather.get_forecasts 服务 '''
        forecast = []
        if self.hass.services.has_service('weather', 'get_forecasts'):
            try:
                response = await self.hass.services.async_call(
                    'weather',
                    'get_forecasts',
                    {'entity_id': entity_id, 'type': 'daily'},
                    blocking=True,
                    return_response=True,
                )
                forecast = (response or {}).get(entity_id, {}).get('forecast', [])
            except Exception as err:  # noqa: BLE001 - 单个实体失败不影响其余回复
                _LOGGER.debug('读取天气预报失败 %s: %s', entity_id, err)
        if not forecast:
            # 兼容仍然暴露 forecast 属性的旧实体
            forecast = attributes.get('forecast', []) or []
        return list(forecast)[:MAX_FORECAST_DAYS]

    # ---------------- 统一设备控制 ----------------
    async def _collect_targets(self, text):
        ''' 收集本轮要控制的实体：点名实体 + 区域（含多区域） '''
        states = []
        seen = set()

        def add(state):
            if state is None or state.entity_id in seen:
                return
            seen.add(state.entity_id)
            states.append(state)

        for entity in self.semantic.entities:
            add(self.hass.states.get(entity.get('entity_id')))

        areas = await self.semantic.find_areas(text)
        if areas:
            word = common_area_word(areas) or alias_word(text) or ''
            for area in areas:
                for entity in await self.semantic.findAll_entity(area, word):
                    add(self.hass.states.get(entity.get('id')))
        return states

    async def device_match(self, text, intent, normalized):
        ''' 统一设备控制：实体/区域/批量 + 动作 + 参数 '''
        if intent.query and not intent.confirm:
            return None
        # 「客厅太暗了」是抱怨，不是「调暗」，交给隐含意图
        if any(word in text for word in COMPLAINT_WORDS):
            return None

        action = intent.action
        params = dict(intent.params)
        # 纠错句「不对，是卧室灯」：沿用上一句的动作
        if action is None and normalized is not None and normalized.correction \
                and self._last_action:
            action = self._last_action
        domains = domain_by_alias(text) or None

        states = await self._collect_targets(text)

        # 批量：「所有/全部/全屋」
        if not states and any(word in text for word in BATCH_WORDS):
            allowed = None
            areas = await self.semantic.find_areas(text)
            if areas:
                allowed = set()
                word = alias_word(text) or ''
                for area in areas:
                    for entity in await self.semantic.findAll_entity(area, word):
                        allowed.add(entity.get('id'))
            states = expand_domain_targets(
                self.hass.states.async_all(), domains, allowed)

        if not states:
            return None

        if action is None and params:
            step = normalized.step if normalized is not None else None
            direction = normalized.direction if normalized is not None else None
            has_value = any(params.get(key) is not None for key in (
                'value', 'number', 'temperature', 'humidity', 'brightness',
                'volume', 'position', 'color_temp', 'option', 'text',
                'duration', 'source', 'mode', 'repeat', 'shuffle'))
            if step or direction:
                if direction == 'up' or (direction is None and any(
                        word in text for word in ('大', '高', '响', '亮', '强', '多'))):
                    action = 'increase'
                elif direction == 'down' or (direction is None and any(
                        word in text for word in ('小', '低', '暗', '弱', '轻', '少'))):
                    action = 'decrease'
                else:
                    action = 'set'
            elif has_value:
                action = 'set'
        if action is None:
            return None

        states = list(states)
        if domains:
            filtered = [state for state in states
                        if state.entity_id.split('.')[0] in domains
                        or state.entity_id.split('.')[0] in ('script', 'scene')]
            states = filtered or states

        calls = []
        speech = []
        entities = []
        danger = []
        danger_names = []

        for state in states:
            domain = state.entity_id.split('.')[0]
            caps = caps_of(domain)
            if caps is None or caps['readonly']:
                continue
            name = state.attributes.get('friendly_name') or state.entity_id
            mapped = map_action(domain, action, text, params)

            # 窗帘/阀门带位置参数时按「设置位置」处理
            if domain in ('cover', 'valve') and mapped in ('open', 'close') \
                    and (params.get('position') is not None or params.get('value') is not None):
                mapped = 'set'

            built, say, error = build(domain, mapped, params, state, text, name)
            if error:
                speech.append(error)
                continue
            if not built:
                continue
            if mapped in caps['dangerous'] and not intent.confirm:
                danger.extend(built)
                danger_names.append(name)
                continue
            calls.extend(built)
            if say:
                speech.append(say)
            entities.append({
                'id': state.entity_id,
                'name': name,
                'state': state.state
            })

        if danger:
            self._pending = {
                'calls': danger,
                'speech': [f'{"/".join(danger_names)}已经准备就绪'],
                'entities': entities,
            }
            return self.intent_result(
                f'要给{"/".join(danger_names)}执行这个操作，说「确认」我再动')

        if not calls:
            if speech:
                return self.intent_result('，'.join(speech))
            return None

        for service, data in calls:
            self.call_service(service, data)
        self._last_action = action
        self.remember_entities(entities)
        return self.intent_result('、'.join(speech), {'entities': entities})

    def _run_pending(self):
        ''' 执行待确认动作 '''
        pending = self._pending or {}
        self._pending = None
        for service, data in pending.get('calls') or []:
            self.call_service(service, data)
        speech = '、'.join(pending.get('speech') or []) or '好的，已执行'
        return self.intent_result(speech, {'entities': pending.get('entities') or []})

    async def weather_match(self, text):
        ''' 天气查询：「今天天气怎么样」「明天要下雨吗」「湿度多少」 '''
        if not any(word in text for word in WEATHER_WORDS):
            return None
        # 句子里已经点名了别的设备（空调湿度、加湿器），交给设备路径
        if any(entity.get('domain') not in ('weather', None)
               for entity in self.semantic.entities):
            return None

        states = [state for state in self.hass.states.async_all()
                  if state.entity_id.startswith('weather.')
                  and state.state not in ('unavailable', 'unknown')]
        if not states:
            return None

        # 先按区域收敛
        areas = await self.semantic.find_areas(text)
        if areas:
            ids = set()
            for area in areas:
                for item in await self.semantic.findAll_entity(area, ''):
                    ids.add(item.get('id'))
            matched = [state for state in states if state.entity_id in ids]
            if matched:
                states = matched

        # 再说实体名（「家里的天气」）
        for entity in self.semantic.entities:
            if entity.get('domain') != 'weather':
                continue
            matched = [state for state in states
                       if state.entity_id == entity.get('entity_id')]
            if matched:
                states = matched
                break

        if len(states) > 1:
            names = [state.attributes.get('friendly_name') or state.entity_id
                     for state in states[:3]]
            return f'有多个天气实体：{"、".join(names)}，你想查哪个？'

        state = states[0]
        attributes = state.attributes
        name = attributes.get('friendly_name') or '天气'
        unit = attributes.get('temperature_unit') or '°C'
        parts = [f'{name}{WEATHER_STATE.get(state.state, state.state)}']

        temperature = attributes.get('temperature')
        if temperature is not None:
            parts.append(f'现在{temperature}{unit}')

        humidity = attributes.get('humidity')
        if humidity is not None and ('湿度' in text or '潮' in text):
            parts.append(f'湿度{humidity}%')

        metrics = (
            ('wind_speed', '风速', attributes.get('wind_speed_unit') or ''),
            ('pressure', '气压', attributes.get('pressure_unit') or ''),
            ('visibility', '能见度', attributes.get('visibility_unit') or ''),
            ('uv_index', '紫外线', ''),
            ('dew_point', '露点', unit),
        )
        for key, label, suffix in metrics:
            if label in text and attributes.get(key) is not None:
                parts.append(f'{label}{attributes[key]}{suffix}')

        want_forecast = any(word in text for word in
                            ('明天', '后天', '未来', '预报', '带伞', '穿什么'))
        if want_forecast:
            forecast = await self.async_forecast(state.entity_id, attributes)
            for index, item in enumerate(forecast[:2]):
                date = '明天' if index == 0 else '后天'
                condition = WEATHER_STATE.get(item.get('condition'), item.get('condition'))
                message = f'{date}{condition}'
                if item.get('temperature') is not None:
                    message += f'最高{item["temperature"]}{unit}'
                if item.get('templow') is not None:
                    message += f'最低{item["templow"]}{unit}'
                if item.get('precipitation_probability') is not None:
                    message += f'降水概率{item["precipitation_probability"]}%'
                parts.append(message)
        elif '雨' in text and state.state not in (
                'rainy', 'pouring', 'lightning', 'lightning-rainy',
                'snowy', 'snowy-rainy'):
            parts.append('现在没在下雨')

        return '，'.join(parts)

    async def query_match(self, text):
        ''' 只读查询：绝不发服务 '''
        if not is_query(text):
            return None
        states = []
        for entity in self.semantic.entities:
            state = self.hass.states.get(entity.get('entity_id'))
            if state is None:
                continue
            if state.entity_id.split('.')[0] in READONLY_DOMAINS:
                states.append(state)
        if not states:
            return None

        parts = []
        for state in states[:5]:
            name = state.attributes.get('friendly_name') or state.entity_id
            unit = state.attributes.get('unit_of_measurement') or ''
            value = state.state
            if value == 'on':
                value = '开着'
            elif value == 'off':
                value = '关着'
            elif value in ('unavailable', 'unknown'):
                value = '离线或未知'
            parts.append(f'{name}{value}{unit}'.replace(' ', ''))
        return '，'.join(parts)

    async def implied_match(self, text):
        ''' 隐含意图：「屋里太暗了」→ 开这个区域的灯 '''
        if not IMPLIED_INTENT:
            return None
        if '暗' not in text and '黑' not in text and '冷' not in text and '热' not in text:
            return None
        areas = await self.semantic.find_areas(text)
        entities = await self.semantic.findAll_entity(areas[0], '') if areas else []
        area_name = areas[0].get('area_name') or '' if areas else ''

        # 没说区域时，只在「设备唯一」的情况下兜底，避免全屋误开
        if not areas:
            word = alias_word(text)
            if word and word in ('空调', '暖气', '热水器'):
                unique = [state for state in self.hass.states.async_all()
                          if state.entity_id.split('.')[0] in ('climate', 'water_heater')
                          and word in (state.attributes.get('friendly_name') or '')]
                if len(unique) == 1:
                    entities = [{'id': unique[0].entity_id,
                                 'domain': unique[0].entity_id.split('.')[0]}]
            elif word and word in ('灯', '照明'):
                unique = [state for state in self.hass.states.async_all()
                          if state.entity_id.startswith('light.')
                          and word in (state.attributes.get('friendly_name') or '')]
                if len(unique) == 1:
                    entities = [{'id': unique[0].entity_id, 'domain': 'light'}]
            if not entities:
                return None

        if '暗' in text or '黑' in text:
            lights = [item for item in entities if item.get('domain') == 'light']
            if lights:
                for item in lights:
                    self.call_service_entity('light.turn_on', item['id'])
                return f'给你把{area_name}的灯打开了'

        if '冷' in text or '热' in text:
            climates = [item for item in entities if item.get('domain') == 'climate']
            if climates:
                state = self.hass.states.get(climates[0]['id'])
                if state is None:
                    return None
                name = state.attributes.get('friendly_name') or climates[0]['id']
                current = state.attributes.get('current_temperature')
                target = state.attributes.get('temperature')
                base = target if target is not None else current
                if base is None:
                    return None
                value = float(base) + (1 if '冷' in text else -1)
                value = max(16, min(30, value))
                self.call_service('climate.set_temperature', {
                    'entity_id': state.entity_id,
                    'temperature': value,
                })
                return f'{name}调到{value}度'
        return None

    async def follow_up_match(self, text, intent=None, normalized=None):
        ''' 省略设备的追问：「再亮一点」「关掉它」「声音大点」 '''
        if not self._last_entities:
            return None

        action = intent.action if intent is not None else None
        step = normalized.step if normalized is not None and normalized.step else 10

        if action in ('increase', 'decrease'):
            up = action == 'increase'
            result = []
            for item in self._last_entities:
                state = self.hass.states.get(item['id'])
                if state is None:
                    continue
                domain = item['domain']
                if domain == 'light':
                    current = brightness_pct(state)
                    if current <= 0:
                        # 灯是关的，「再亮一点」直接给中等亮度
                        value = 50
                    else:
                        value = max(1, min(100, current + (step if up else -step)))
                    self.call_service('light.turn_on', {
                        'entity_id': item['id'],
                        'brightness_pct': value,
                    })
                    result.append(f'{item["name"]}亮度{value}%')
                elif domain == 'media_player':
                    service = 'volume_up' if up else 'volume_down'
                    if self.hass.services.has_service('media_player', service):
                        self.call_service_entity(f'media_player.{service}', item['id'])
                        result.append(f'{item["name"]}音量{"增大" if up else "减小"}')
                elif domain == 'climate':
                    current = state.attributes.get('temperature')
                    if current is None:
                        continue
                    value = max(16, min(30, float(current) + (1 if up else -1)))
                    self.call_service('climate.set_temperature', {
                        'entity_id': item['id'],
                        'temperature': value,
                    })
                    result.append(f'{item["name"]}调到{value}度')
                elif domain == 'cover':
                    current = state.attributes.get('current_position') or 0
                    value = max(0, min(100, int(current) + (step if up else -step)))
                    self.call_service('cover.set_cover_position', {
                        'entity_id': item['id'],
                        'position': value,
                    })
                    result.append(f'{item["name"]}开到{value}%')
            if result:
                return '、'.join(result)
            return None

        if action in ('off', 'stop'):
            result = []
            for item in self._last_entities:
                domain = item['domain']
                if domain in ('scene', 'script', 'automation'):
                    continue
                service = 'turn_off'
                if domain == 'cover':
                    service = 'close_cover'
                elif domain == 'lock':
                    service = 'lock'
                elif domain == 'media_player':
                    service = 'media_stop'
                if not self.hass.services.has_service(domain, service):
                    continue
                self.call_service_entity(f'{domain}.{service}', item['id'])
                result.append(f'关闭{item["name"]}')
            if result:
                return '、'.join(result)
            return None

        if action in ('on', 'open') and len(text) <= 6:
            result = []
            for item in self._last_entities:
                domain = item['domain']
                service = 'turn_on'
                if domain == 'cover':
                    service = 'open_cover'
                elif domain == 'lock':
                    service = 'unlock'
                if not self.hass.services.has_service(domain, service):
                    continue
                self.call_service_entity(f'{domain}.{service}', item['id'])
                result.append(f'打开{item["name"]}')
            if result:
                return '、'.join(result)

    def trim_char(self, text):
        return text.strip(' 。，、＇：∶；?‘’“”〝〞ˆˇ﹕︰﹔﹖﹑·¨….¸;！´？！～—ˉ｜‖＂〃｀@﹫¡¿﹏﹋﹌︴々﹟#﹩$﹠&﹪%*﹡﹢﹦﹤‐￣¯―﹨ˆ˜﹍﹎+=<­­＿_-\ˇ~﹉﹊（）〈〉‹›﹛﹜『』〖〗［］《》〔〕{}「」【】︵︷︿︹︽_﹁﹃︻︶︸﹀︺︾ˉ﹂﹄︼')

    # Chat robot
    async def chat_robot(self, text):
        message = "语音小助手无法识别这个命令"
        try:
            # 海尔机器人
            result = await self.haier_robot(text)
            if result is not None and result.get('response'):
                message = result['response']
        except Exception as e:  # noqa: BLE001 - 兜底机器人失败不应影响整轮对话
            _LOGGER.exception("chat_robot error: %s", e)
        return message

    async def haier_robot(self, text):
        ''' 海尔机器人（内置兜底，凭据不对外暴露） '''
        return await async_haier_robot(self.hass, text)

    # Parsing template
    async def template(self, message):
        tpl = template.Template(message, self.hass)
        result = tpl.async_render(None)
        # 新版 HA 的 async_render 是协程，旧版是同步函数
        if inspect.isawaitable(result):
            result = await result
        return result

    # 返回意图结果
    def intent_result(self, message, extra_data=None):
        message = '' if message is None else str(message)
        limit = MAX_SPEECH_LENGTH
        if extra_data is not None and len(extra_data.get('entities') or []) > 1:
            limit = MAX_SPEECH_STATUS_LENGTH
        message = self.trim_speech(message, limit)
        intent_result = intent.IntentResponse(self.hass.config.language)
        speech_type = getattr(intent, 'IntentResponseSpeech', None)
        if speech_type is not None:
            intent_result.async_set_speech(message, speech_type.PLAIN, extra_data)
        else:
            intent_result.async_set_speech(message, 'plain', extra_data)
        return intent_result

    def trim_speech(self, message, limit=MAX_SPEECH_LENGTH):
        ''' 语音播报不宜过长，超长时在标点处截断 '''
        if len(message) <= limit:
            return message
        cut = message[:limit]
        for sep in ('。', '；', '\n', '、', '，'):
            index = cut.rfind(sep)
            if index > limit * 0.6:
                return cut[:index + 1]
        return cut.rstrip() + '…'

    # 异步调用服务
    def call_service(self, service, data=None):
        if data is None:
            data = {}
        arr = service.split('.')
        self.hass.async_create_task(
            self.hass.services.async_call(arr[0], arr[1], data, blocking=True))

    def call_service_entity(self, service, entity_id):
        self.call_service(service, {'entity_id': entity_id})
