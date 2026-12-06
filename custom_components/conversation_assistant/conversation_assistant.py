import inspect
import logging
import re

from homeassistant.helpers import intent, template

from .haier import async_haier_robot
from .semantic import Semantic

_LOGGER = logging.getLogger(__name__)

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
WECHAT_RE = re.compile(r'微信定位(\d+\.\d+),(\d+\.\d+)')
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


class ConversationAssistant():

    def __init__(self, hass, entry):

        self.id = entry.entry_id
        self.entry = entry
        self.hass = hass
        self.semantic = Semantic(hass)
        self._last_entities = []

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

        extra_data = None
        entities = self.semantic.entities
        # 命令中包含设备
        if len(entities) > 0:
            extra_data = {
                'entities': self.semantic.extra_entities
            }

            # trigger / activate / light / media_player / climate
            for matcher in (
                self.trigger_match,
                self.activate_match,
                self.light_match,
                self.media_player_match,
                self.climate_match,
            ):
                result = await matcher(text)
                if result is not None:
                    self.remember_entities()
                    return self.intent_result(result, extra_data)

        # 批量指令：「打开所有灯」「关闭客厅全部开关」
        result = await self.batch_match(text)
        if result is not None:
            self.remember_entities(result.get('entities'))
            return self.intent_result(result.get('message'), {
                'entities': result.get('entities')
            })

        # 设备开关操作匹配
        result = await self.turn_match(text)
        if result is not None:
            self.remember_entities(result.get('entities'))
            return self.intent_result(result.get('message'), {
                'entities': result.get('entities')
            })

        # 追问：「再亮一点」「关掉它」
        result = await self.follow_up_match(text)
        if result is not None:
            return self.intent_result(result)

        # 微信位置匹配
        result = await self.wechat_match(text)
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

    async def activate_match(self, text):
        entities = self.semantic.entities
        if len(entities) > 0:
            result = []
            for entity in entities:
                domain = entity.get('domain')
                if ['scene'].count(domain) > 0 and ('激活' in text or '启用' in text or '启动' in text):
                    entity_name = entity['entity_name']
                    self.call_service_entity(
                        'scene.turn_on', entity['entity_id'])
                    result.append(f'{domain_name(domain)}{entity_name}')
            if len(result) > 0:
                return f"正在激活{'、'.join(result)}"

    async def trigger_match(self, text):
        entities = self.semantic.entities
        if len(entities) > 0:
            result = []
            for entity in entities:
                domain = entity.get('domain')
                if ['automation', 'input_button', 'button', 'script', 'alarm_control_panel'].count(domain) > 0 and '触发' in text:
                    service = ''
                    if domain == 'automation':
                        service = 'trigger'
                    elif domain == 'script':
                        service = 'turn_on'
                    elif domain == 'alarm_control_panel':
                        service = 'alarm_trigger'
                    else:
                        service = 'press'

                    if service != '':
                        entity_id = entity['entity_id']
                        entity_name = entity['entity_name']
                        self.call_service_entity(
                            f'{domain}.{service}', entity_id)
                        result.append(f'{domain_name(domain)}{entity_name}')
            if len(result) > 0:
                return f"正在触发{'、'.join(result)}"

    async def light_match(self, text):
        entities = self.semantic.entities
        if len(entities) > 0:
            result = []
            for entity in entities:
                domain = entity.get('domain')
                if domain == 'light':
                    entity_id = entity.get('entity_id')
                    entity_name = entity.get('entity_name')
                    brightness = None
                    if '最亮' in text:
                        brightness = 100
                    elif '最暗' in text:
                        brightness = 1
                    elif '亮度' in text:
                        value = number_after(text, ('亮度',))
                        if value is not None:
                            brightness = max(1, min(100, value))
                    else:
                        # 「调到20%」这种不带「亮度」的写法
                        match = PERCENT_RE.search(text)
                        if match is not None:
                            brightness = max(1, min(100, int(match.group(1))))

                    # 颜色（最长颜色词优先）
                    color_key = None
                    findX = LIGHT_COLOR_RE.findall(text)
                    if len(findX) > 0:
                        color_key = findX[0]

                    service_data = {'entity_id': entity_id}
                    parts = []
                    if brightness is not None:
                        service_data['brightness_pct'] = brightness
                        parts.append(f'亮度正在设为{brightness}%')
                    if color_key is not None:
                        service_data['color_name'] = LIGHT_COLORS[color_key]
                        parts.append(f'颜色调整为{color_key}')

                    if parts:
                        self.call_service('light.turn_on', service_data)
                        result.append(f'{entity_name}的' + '、'.join(parts))

            if len(result) > 0:
                return '、'.join(result)

    async def media_player_match(self, text):
        entities = self.semantic.entities
        if len(entities) > 0:
            result = []
            for entity in entities:
                domain = entity.get('domain')
                if domain == 'media_player':
                    entity_id = entity.get('entity_id')
                    entity_name = entity.get('entity_name')
                    # prev or next
                    findX = TRACK_RE.findall(text)
                    if len(findX) > 0:
                        if findX[0][0] == '上':
                            self.call_service_entity(
                                'media_player.media_previous_track', entity_id)
                        else:
                            self.call_service_entity(
                                'media_player.media_next_track', entity_id)
                        return f'{entity_name}{findX[0][0]}一首'

                    # 音量类指令先判断，避免「播放音乐声音大点」被「播放」提前 return
                    if VOLUME_DOWN_RE.search(text):
                        self.call_service_entity(
                            'media_player.volume_down', entity_id)
                        return f'{entity_name}音量减少'

                    if VOLUME_UP_RE.search(text):
                        self.call_service_entity(
                            'media_player.volume_up', entity_id)
                        return f'{entity_name}音量增加'

                    if '声音' in text or '音量' in text:
                        value = number_after(text, ('音量', '声音'))
                        if value is not None:
                            volume_level = max(0, min(100, value))
                            self.call_service('media_player.volume_set', {
                                'entity_id': entity_id,
                                'volume_level': volume_level / 100.0
                            })
                            result.append(
                                f'{entity_name}音量正在调整为{volume_level}%')
                            continue

                    # play or pause
                    if '播放' in text:
                        self.call_service_entity(
                            'media_player.media_play', entity_id)
                        return f'{entity_name}播放'
                    if '暂停' in text:
                        self.call_service_entity(
                            'media_player.media_pause', entity_id)
                        return f'{entity_name}暂停'
            if len(result) > 0:
                return '、'.join(result)

    async def climate_match(self, text):
        entities = self.semantic.entities
        if len(entities) > 0:
            result = []
            for entity in entities:
                domain = entity.get('domain')
                if domain == 'climate':
                    entity_id = entity.get('entity_id')
                    entity_name = entity.get('entity_name')

                    hvac_mode = ''
                    if '自动模式' in text:
                        hvac_mode = 'auto'
                    if '制热模式' in text:
                        hvac_mode = 'heat'
                    if '制冷模式' in text:
                        hvac_mode = 'cool'
                    if '除湿模式' in text:
                        hvac_mode = 'dry'
                    if '仅送风模式' in text:
                        hvac_mode = 'fan_only'

                    if hvac_mode != '':
                        self.call_service('climate.set_hvac_mode', {
                            'entity_id': entity_id,
                            'hvac_mode': hvac_mode
                        })
                        result.append(f'{entity_name}运行模式设为{hvac_mode}')
                        continue

                    # set temperature
                    if '度' in text and ('设' in text or '调' in text):
                        value = number_after(text, ('温度', '湿度', '调到', '设为'))
                        if value is not None:
                            # humidity
                            if '湿度' in text:
                                self.call_service('climate.set_humidity', {
                                    'entity_id': entity_id,
                                    'humidity': max(0, min(100, value))
                                })
                                return f'{entity_name}湿度调整为{value}%'
                            # temperature
                            self.call_service('climate.set_temperature', {
                                'entity_id': entity_id,
                                'temperature': value
                            })
                            result.append(f'{entity_name}温度调整为{value}摄氏度')
                            continue
            if len(result) > 0:
                return '、'.join(result)

    async def batch_match(self, text):
        ''' 「打开所有灯」「关闭客厅全部开关」 '''
        if not any(word in text for word in BATCH_WORDS):
            return None
        turn_on = any(word in text for word in ('打开', '开启', '开一下', '开下'))
        turn_off = any(word in text for word in ('关闭', '关掉', '关上', '关一下', '关下'))
        if not turn_on and not turn_off:
            return None
        off = turn_off and not turn_on

        domains = {domain for keyword, domain in BATCH_KEYWORDS.items() if keyword in text}
        areas = await self.semantic.find_areas(text)
        if not domains and not areas:
            return None

        allowed_ids = None
        if areas:
            allowed_ids = set()
            for area in areas:
                allowed_ids.update(
                    entity['id']
                    for entity in await self.semantic.findAll_entity(area, ''))

        service = 'turn_off' if off else 'turn_on'
        result = []
        entities = []
        for state in self.hass.states.async_all():
            domain = state.domain
            if domains:
                if domain not in domains:
                    continue
            elif domain not in CONTROLLABLE_DOMAINS:
                continue
            if allowed_ids is not None and state.entity_id not in allowed_ids:
                continue
            actual = service
            if domain == 'cover':
                actual = 'close_cover' if off else 'open_cover'
            elif domain == 'lock':
                actual = 'lock' if off else 'unlock'
            elif domain == 'media_player' and off:
                actual = 'media_stop'
            if not self.hass.services.has_service(domain, actual):
                continue
            name = state.attributes.get('friendly_name') or state.entity_id
            self.call_service_entity(f'{domain}.{actual}', state.entity_id)
            entities.append({
                'id': state.entity_id,
                'name': name,
                'state': state.state
            })
            result.append(
                ('关闭' if off else '打开') + name)

        if result:
            return {
                'message': '、'.join(result),
                'entities': entities
            }

    async def turn_match(self, text):
        result = []
        turnOn_text = ''
        turnOff_text = ''
        matchTurnOn = self.semantic.parser_match(text, '打开|开启|开一下|开下')
        matchTurnOff = self.semantic.parser_match(text, '关闭|关掉|关上|关一下|关下')
        if matchTurnOn is not None and matchTurnOff is not None:
            if matchTurnOn[0] != '':
                turnOn_text = matchTurnOn[2]
            if matchTurnOff[0] != '':
                turnOff_text = matchTurnOff[2]

            if matchTurnOn[0] == '':
                turnOn_text = matchTurnOn[2].split(matchTurnOff[1])[0]
            if matchTurnOff[0] == '':
                turnOff_text = matchTurnOff[2].split(matchTurnOn[1])[0]
        elif matchTurnOn is not None:
            if matchTurnOn[0] != '':
                turnOn_text = matchTurnOn[0]
            if matchTurnOn[2] != '':
                turnOn_text = matchTurnOn[2]
        elif matchTurnOff is not None:
            if matchTurnOff[0] != '':
                turnOff_text = matchTurnOff[0]
            if matchTurnOff[2] != '':
                turnOff_text = matchTurnOff[2]

        extra_entities = []
        seen_on = set()
        seen_off = set()
        # single device
        turnOn_entities = await self.semantic.find_entity_multiple(turnOn_text)
        if len(turnOn_entities) > 0:
            for entity in turnOn_entities:
                domain = entity.get('domain')
                entity_id = entity.get('id')
                entity_name = entity.get('name')
                entity_state = entity.get('state')
                if entity_id in seen_on:
                    continue
                seen_on.add(entity_id)
                extra_entities.append({
                    'id': entity_id,
                    'name': entity_name,
                    'state': entity_state
                })
                service = 'turn_on'
                if domain == 'cover':
                    service = 'open_cover'
                elif domain == 'lock':
                    service = 'unlock'
                if self.hass.services.has_service(domain, service):
                    self.call_service_entity(f'{domain}.{service}', entity_id)
                    result.append(f'打开{entity_name}')

        turnOff_entities = await self.semantic.find_entity_multiple(turnOff_text)
        if len(turnOff_entities) > 0:
            for entity in turnOff_entities:
                domain = entity.get('domain')
                entity_id = entity.get('id')
                entity_name = entity.get('name')
                entity_state = entity.get('state')
                if entity_id in seen_off:
                    continue
                seen_off.add(entity_id)
                extra_entities.append({
                    'id': entity_id,
                    'name': entity_name,
                    'state': entity_state
                })
                service = 'turn_off'
                if domain == 'cover':
                    service = 'close_cover'
                elif domain == 'lock':
                    service = 'lock'
                if self.hass.services.has_service(domain, service):
                    self.call_service_entity(f'{domain}.{service}', entity_id)
                    result.append(f'关闭{entity_name}')

        # in area（支持「客厅和卧室的灯」这种多区域）
        areas = await self.semantic.find_areas(turnOn_text)
        common_word = common_area_word(areas)
        for area in areas:
            entities = await self.semantic.findAll_entity(area, common_word)
            for entity in entities:
                domain = entity.get('domain')
                entity_id = entity.get('id')
                entity_name = entity.get('name')
                entity_state = entity.get('state')
                if entity_id in seen_on:
                    continue
                seen_on.add(entity_id)
                extra_entities.append({
                    'id': entity_id,
                    'name': entity_name,
                    'state': entity_state
                })
                service = 'turn_on'
                if domain == 'cover':
                    service = 'open_cover'
                elif domain == 'lock':
                    service = 'unlock'
                if self.hass.services.has_service(domain, service):
                    self.call_service_entity(f'{domain}.{service}', entity_id)
                    result.append(f'打开{entity_name}')

        areas = await self.semantic.find_areas(turnOff_text)
        common_word = common_area_word(areas)
        for area in areas:
            entities = await self.semantic.findAll_entity(area, common_word)
            for entity in entities:
                domain = entity.get('domain')
                entity_id = entity.get('id')
                entity_name = entity.get('name')
                entity_state = entity.get('state')
                if entity_id in seen_off:
                    continue
                seen_off.add(entity_id)
                extra_entities.append({
                    'id': entity_id,
                    'name': entity_name,
                    'state': entity_state
                })
                service = 'turn_off'
                if domain == 'cover':
                    service = 'close_cover'
                elif domain == 'lock':
                    service = 'lock'
                if self.hass.services.has_service(domain, service):
                    self.call_service_entity(f'{domain}.{service}', entity_id)
                    result.append(f'关闭{entity_name}')

        if len(result) > 0:
            return {
                'message': '、'.join(result),
                'entities': extra_entities
            }

    async def follow_up_match(self, text):
        ''' 「再亮一点」「关掉它」这类省略设备的追问 '''
        if not self._last_entities:
            return None

        if text in FOLLOW_UP_LIGHT_UP or text in FOLLOW_UP_LIGHT_DOWN:
            step = 10 if text in FOLLOW_UP_LIGHT_UP else -10
            result = []
            for item in self._last_entities:
                if item['domain'] != 'light':
                    continue
                state = self.hass.states.get(item['id'])
                if state is None:
                    continue
                brightness = state.attributes.get('brightness')
                current = 100 if brightness is None else round(brightness * 100 / 255)
                value = max(1, min(100, current + step))
                self.call_service('light.turn_on', {
                    'entity_id': item['id'],
                    'brightness_pct': value,
                })
                result.append(f'{item["name"]}亮度调整为{value}%')
            if result:
                return '、'.join(result)

        if text in FOLLOW_UP_VOLUME_UP or text in FOLLOW_UP_VOLUME_DOWN:
            service = 'volume_up' if text in FOLLOW_UP_VOLUME_UP else 'volume_down'
            text_name = '增大' if text in FOLLOW_UP_VOLUME_UP else '减小'
            result = []
            for item in self._last_entities:
                if item['domain'] != 'media_player':
                    continue
                if not self.hass.services.has_service('media_player', service):
                    continue
                self.call_service_entity(
                    f'media_player.{service}', item['id'])
                result.append(f'{item["name"]}音量{text_name}')
            if result:
                return '、'.join(result)

        if text in FOLLOW_UP_OFF:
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

    async def wechat_match(self, text):
        findX = WECHAT_RE.findall(text)
        if len(findX) > 0:
            if not self.hass.states.async_all():
                return None
            location = findX[0]
            latitude = location[0]
            longitude = location[1]
            var_str = '{% set location = { "latitude": ' + \
                latitude + ', "longitude": ' + longitude + ' } %}'
            result = await self.template(var_str + '''{% set state = closest(location.latitude,location.longitude, states) %}
距离最近的实体【{{ state.name }}】
距离【{{ state.name }}】{{ distance(location.latitude,location.longitude, state) | round(2) }}公里''')
            # 没有 home zone 时不拼家的距离，避免模板报错
            home = self.hass.states.get('zone.home')
            if home is not None:
                home_name = home.attributes.get('friendly_name') or '家'
                home_distance = await self.template(
                    var_str + '{{ distance(location.latitude,location.longitude) | round(2) }}')
                result += f'\n距离【{home_name}】{home_distance}公里'
            return result

    # Remove the front and back punctuation marks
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
