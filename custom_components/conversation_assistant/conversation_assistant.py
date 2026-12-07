import inspect
import logging
import re
import time
from datetime import datetime, timedelta

from homeassistant.helpers import intent, template

from .device_control import _brightness_pct as brightness_pct
from .device_control import build, expand_domain_targets
from .domain_table import DOMAIN_ALIAS, DOMAIN_CAPS, caps_of, domain_by_alias
from .haier import async_haier_robot
from .intent_parser import ACTION_WORDS, is_query, parse
from .normalizer import normalize
from .semantic import Semantic
from .state_text import WEATHER_STATE, state_text, text_for

try:
    from homeassistant.util import dt as dt_util
except Exception:  # noqa: BLE001 - 旧版本或测试环境没有该模块
    dt_util = None

_LOGGER = logging.getLogger(__name__)

# 天气意图关键词（命中即走天气播报，不看实体名）
WEATHER_WORDS = (
    '天气', '气温', '下雨', '下雪', '刮风', '风力', '雾霾',
    '紫外线', '空气质量', '带伞', '穿什么', '冷不冷', '热不热', '湿度',
    '温度', '多少度', '几度', '预报', '一周', '几天', '体感', '露点',
    '气压', '能见度', '降水量', '降水概率', '云量', '阵风', '日出', '日落',
    '风大', '大风', '有风', '风向', '往哪吹', '吹哪边',
    '潮', '闷', '干不干',
)
# 星期说法
WEEKDAY_WORDS = {
    '一': 0, '二': 1, '三': 2, '四': 3, '五': 4, '六': 5, '日': 6, '天': 6,
}
WIND_DIRECTIONS = ('北', '东北', '东', '东南', '南', '西南', '西', '西北')
# 下雨/下雪的天气状态
RAIN_STATES = ('rainy', 'pouring', 'lightning', 'lightning-rainy',
               'snowy', 'snowy-rainy', 'hail')
# 隐含意图（「屋里太暗了」→ 开灯）默认开启，改 False 可整体关掉
IMPLIED_INTENT = True
# 抱怨式表达：不当成「调亮度/调温」，交给隐含意图
COMPLAINT_WORDS = (
    '太暗', '好暗', '有点暗', '太黑', '好黑', '有点黑',
    '太冷', '好冷', '有点冷', '太热', '好热', '有点热',
)
# 请求词：出现即视为「让我去做」，不与查询抢路
REQUEST_WORDS = ('帮我', '请帮', '麻烦', '给我', '把', '替我')
# 动作 → 最常见说法（反问后回填句子用）
ACTION_WORD = {}
for _word, _action in ACTION_WORDS:
    ACTION_WORD.setdefault(_action, _word)
# 危险动作确认只认整句确认词，避免「对，是卧室灯」误触发
# 只做整句比对，句子里多带设备名/纠正内容的都不算确认
STRICT_CONFIRM = ('确认', '确定', '确认执行', '是的', '对', '对呀', '没错', '就这个',
                  '没问题', '执行吧', '执行', '好的', '好', '可以', '行', '嗯',
                  '开', '关', '就这样')
# 会话上下文有效期（秒）：待确认动作、待澄清设备、上一轮实体超时全部作废
CONTEXT_TTL = 300

# 天气状态中文说法统一放在 state_text 模块里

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
# 天气预报最多取几天（一周）与最多念几天
MAX_WEATHER_FORECAST = 8
MAX_FORECAST_DAYS = 7
# 天气播报可以比普通回复长
MAX_WEATHER_SPEECH_LENGTH = 320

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


# ---------------- 天气小工具 ----------------
def weather_today():
    ''' 当前日期（跟随 HA 时区） '''
    if dt_util is not None:
        try:
            return dt_util.now().date()
        except Exception:  # noqa: BLE001
            pass
    return datetime.now().date()


def weather_moment(value):
    ''' 解析预报时间，失败返回 None '''
    if not value:
        return None
    text = str(value).replace('Z', '+00:00')
    for parser in (datetime.fromisoformat,):
        try:
            return parser(text)
        except ValueError:
            continue
    try:
        return datetime.strptime(text[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None


def weather_day_label(moment, today):
    ''' 今天 / 明天 / 后天 / 周X '''
    if moment is None:
        return ''
    delta = (moment.date() - today).days
    if delta == 0:
        return '今天'
    if delta == 1:
        return '明天'
    if delta == 2:
        return '后天'
    return '周' + WEEKDAY_WORDS_INV[moment.weekday()]


WEEKDAY_WORDS_INV = ('一', '二', '三', '四', '五', '六', '日')


def weather_clock(moment):
    ''' 12:30 这种时间点 '''
    if moment is None:
        return ''
    return f'{moment.hour}点{moment.minute:02d}分'


def wind_direction(bearing):
    if bearing is None:
        return None
    try:
        index = int((float(bearing) % 360 + 22.5) // 45) % 8
    except (TypeError, ValueError):
        return None
    return WIND_DIRECTIONS[index]


CN_DAY_NUMBERS = {'一': 1, '两': 2, '二': 2, '三': 3, '四': 4,
                  '五': 5, '六': 6, '七': 7}


def parse_day_count(text):
    ''' 「一周」「三天」「5天」→ 天数；避开「周三天气」这种误判 '''
    if '一周' in text or '一星期' in text or '一个星期' in text:
        return 7
    match = re.search(r'([一两二三四五六七1-7])\s*天(?!气)', text)
    if match is None:
        return 0
    value = match.group(1)
    return int(value) if value.isdigit() else CN_DAY_NUMBERS[value]


def parse_weekdays(text):
    ''' 「周三」「星期三」「礼拜天」→ [0-6]，支持「周六周日」 '''
    days = []
    for pattern in (r'周([一二三四五六日天])', r'星期([一二三四五六日天])',
                    r'礼拜([一二三四五六日天])'):
        for match in re.finditer(pattern, text):
            day = WEEKDAY_WORDS[match.group(1)]
            if day not in days:
                days.append(day)
    return days


def parse_weekday(text):
    ''' 兼容单星期的旧调用 '''
    days = parse_weekdays(text)
    return days[0] if days else None


def clothing_advice(high):
    ''' 按最高温给穿衣建议 '''
    if high is None:
        return None
    if high >= 30:
        return '短袖就行'
    if high >= 24:
        return '短袖或薄长袖'
    if high >= 18:
        return '薄外套'
    if high >= 12:
        return '外套'
    return '厚外套'


def pick_forecast(text, pairs, today, forecast_type, daily_count, weekdays):
    ''' 按句子选要念哪几段预报：一周 / 周末 / 下周 / 周X / 明天 / 白天晚上 / 几点 '''
    if forecast_type == 'hourly':
        return pairs[:6], 'hourly'
    if forecast_type == 'twice_daily':
        is_day = any(word in text for word in ('白天', '上午', '下午'))
        is_night = any(word in text for word in ('晚上', '夜间'))
        if is_day or is_night:
            wanted = [pair for pair in pairs
                      if bool(pair[1].get('is_daytime')) == is_day]
            return (wanted or pairs)[:2], 'twice_daily'
        return pairs[:2], 'twice_daily'

    dated = [pair for pair in pairs if pair[0] is not None]
    if '周末' in text:
        return [pair for pair in dated if pair[0].weekday() >= 5][:2], 'daily'
    if '下周' in text:
        start = today + timedelta(days=7 - today.weekday())
        end = start + timedelta(days=7)
        return [pair for pair in dated
                if start <= pair[0].date() < end][:7], 'daily'
    if '这周' in text or '本周' in text:
        end = today + timedelta(days=6 - today.weekday())
        return [pair for pair in dated if pair[0].date() <= end], 'daily'
    if weekdays:
        return [pair for pair in dated
                if pair[0].weekday() in weekdays][:len(weekdays)], 'daily'
    if '大后天' in text:
        return [pair for pair in dated if (pair[0].date() - today).days == 3][:1], 'daily'
    if '后天' in text:
        return [pair for pair in dated if (pair[0].date() - today).days == 2][:1], 'daily'
    if '明天' in text:
        return [pair for pair in dated if (pair[0].date() - today).days == 1][:1], 'daily'
    if '今天' in text:
        return [pair for pair in dated if (pair[0].date() - today).days == 0][:1], 'daily'
    if daily_count:
        return pairs[:daily_count], 'daily'
    if '冷不冷' in text or '热不热' in text:
        today_item = [pair for pair in dated
                      if (pair[0].date() - today).days == 0]
        if today_item:
            return today_item[:1], 'daily'
    return pairs[:2], 'daily'


def sensor_by_keyword(hass, keywords):
    ''' 按名称找只读传感器（空气质量、紫外线等） '''
    for state in hass.states.async_all():
        if not state.entity_id.startswith('sensor.'):
            continue
        name = state.attributes.get('friendly_name') or ''
        if any(keyword.lower() in name.lower() for keyword in keywords):
            return state
    return None


class ConversationAssistant():

    def __init__(self, hass, entry):

        self.id = entry.entry_id
        self.entry = entry
        self.hass = hass
        self.semantic = Semantic(hass)
        self._last_entities = []
        self._last_action = None
        self._pending = None
        self._clarify = None
        # 本轮提示：「旧动作已取消」「上下文已过期」
        self._note = None
        self._expired = []
        self._expired_names = []
        # 唯一候选直接执行、改口纠正沿用动作
        self._clarify_auto = None
        self._carry = None
        # 每个会话独立上下文（按 conversation_id 区分），最多保留 32 个
        self._contexts = {}
        self._contexts_limit = 32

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

    # 取/存会话上下文：待确认动作、上一轮动作、上一轮实体、待澄清设备
    def _load_context(self, key):
        ctx = self._contexts.get(key) or {}
        # 超时整条作废：避免隔很久说「确认」执行旧动作、或「把门打开」沿用旧实体
        self._expired = []
        self._expired_names = []
        if ctx and time.time() - ctx.get('ts', 0) > CONTEXT_TTL:
            if ctx.get('pending'):
                self._expired.append('pending')
            clarify = ctx.get('clarify') or {}
            if clarify:
                self._expired.append('clarify')
                for item in (clarify.get('all') or clarify.get('candidates') or []):
                    if item.get('name'):
                        self._expired_names.append(item['name'])
            ctx = {}
        self._pending = ctx.get('pending')
        self._last_entities = ctx.get('last_entities') or []
        self._last_action = ctx.get('last_action')
        self._clarify = ctx.get('clarify')

    def _save_context(self, key):
        self._contexts.pop(key, None)
        self._contexts[key] = {
            'pending': self._pending,
            'last_entities': self._last_entities,
            'last_action': self._last_action,
            'clarify': self._clarify,
            'ts': time.time(),
        }
        while len(self._contexts) > self._contexts_limit:
            self._contexts.pop(next(iter(self._contexts)), None)

    # Voice service processing
    async def async_process(self, text, conversation_id=None):
        key = conversation_id or '_default'
        self._load_context(key)
        try:
            return await self._async_dispatch(text)
        finally:
            self._save_context(key)

    async def _async_dispatch(self, text):
        ''' 一句里既问状态又下命令时，按逗号拆开分别处理 '''
        clauses = self._split_clauses(text)
        if clauses:
            parts = []
            extra = None
            pendings = []
            for clause in clauses:
                response = await self._async_process(clause)
                say = self._speech_of(response)
                if say:
                    parts.append(say)
                extra = extra or self._extra_of(response)
                # 各段产生的待确认动作要合并，不能被下一段顶掉
                if self._pending:
                    pendings.append(self._pending)
                    self._pending = None
            if pendings:
                self._pending = self._merge_pending(pendings)
            if parts:
                return self.intent_result('；'.join(self._merge_parts(parts)), extra)
        return await self._async_process(text)

    # 设备名结尾的常见字，用来把「客厅灯关着」拆成 名字 + 状态
    DEVICE_TAIL = ('灯', '门', '窗', '锁', '空调', '电视', '风扇', '插座', '加湿器',
                   '扫地机', '音响', '音箱', '幕布', '热水器', '净化器', '窗帘', '摄像头')

    @classmethod
    def _split_label(cls, part):
        for tail in cls.DEVICE_TAIL:
            index = part.find(tail)
            if 0 <= index < len(part) - len(tail):
                return part[:index + len(tail)], part[index + len(tail):]
        return None, part

    @classmethod
    def _merge_parts(cls, parts):
        ''' 同一设备既问状态又下命令时，去掉重复的设备名：
        「客厅灯关着」+「客厅灯亮度50%」→「客厅灯关着，已调到50%」 '''
        merged = []
        seen = set()
        for part in parts:
            label, rest = cls._split_label(part)
            if label and label in seen and rest:
                value = re.match(r'^(亮度|音量|温度|湿度|位置)(\d+)(%|度)?$', rest)
                if value:
                    unit = '%' if value.group(1) in ('亮度', '音量', '位置') else '度'
                    merged[-1] = f'{merged[-1]}，已调到{value.group(2)}{unit}'
                else:
                    merged[-1] = f'{merged[-1]}，{rest}'
                continue
            if label:
                seen.add(label)
            merged.append(part)
        return merged

    @staticmethod
    def _merge_pending(pendings):
        ''' 多段拆句各自产生的待确认动作合并成一条 '''
        merged = {'calls': [], 'speech': [], 'entities': [], 'labels': []}
        seen = set()
        for pending in pendings:
            merged['calls'] += pending.get('calls') or []
            merged['speech'] += pending.get('speech') or []
            merged['entities'] += pending.get('entities') or []
            for label in (pending.get('label') or '').split('/'):
                if label and label not in seen:
                    seen.add(label)
                    merged['labels'].append(label)
        merged['label'] = '/'.join(merged.pop('labels'))
        return merged

    def _split_clauses(self, text):
        parts = [part.strip() for part in re.split(r'[，,。；;！!]', text)
                 if len(part.strip()) >= 2]
        parts = [part for part in parts
                 if part not in ('在吗', '在不在', '你好', '嗨', '嗯', '那个')]
        if not (2 <= len(parts) <= 4):
            return None
        if not any(is_query(part) for part in parts):
            return None
        if not any(parse(part).action is not None
                   or any(word in part for word in REQUEST_WORDS) for part in parts):
            return None
        return parts

    @staticmethod
    def _speech_of(response):
        speech = getattr(response, 'speech', None)
        if isinstance(speech, str):
            return speech
        if isinstance(speech, dict):
            plain = speech.get('plain')
            if isinstance(plain, dict):
                return plain.get('speech')
        return None

    @staticmethod
    def _extra_of(response):
        speech = getattr(response, 'speech', None)
        if isinstance(speech, dict):
            plain = speech.get('plain')
            if isinstance(plain, dict):
                return plain.get('extra_data')
        return None

    async def _async_process(self, text):
        ''' 处理一轮，顺手把「旧动作已取消」这类提示补进播报 '''
        self._note = None
        response = await self._process_once(text)
        note, self._note = self._note, None
        if not note:
            return response
        speech = self._speech_of(response)
        merged = f'{speech}（{note}）' if speech else note
        return self.intent_result(merged, self._extra_of(response))

    async def _process_once(self, text):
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
        if text and not re.sub(r'[\s，,。.！!？?、~～…；;]+', '', text):
            return self.intent_result('没有接收到控制命令')
        if not text:
            return self.intent_result('没有接收到控制命令')

        intent = parse(text, normalized)

        # 上一轮反问「是哪个设备」：这轮点名了就接着办
        if self._clarify is not None:
            cands = self._clarify.get('candidates') or []
            if len(cands) > 1 and self._is_strict_confirm(text):
                names = '、'.join(item['name'] for item in cands)
                return self.intent_result(f'还得说一下是哪个，是{names}吗？')
            resolved = self._resolve_clarify(text, intent)
            if resolved is not None:
                text, intent = resolved

        # 上下文过期后还接着说名字/确认：明确告诉用户旧动作已不作数
        if self._expired and intent.action is None and not intent.query:
            if 'pending' in self._expired and self._is_strict_confirm(text):
                self._expired = []
                return self.intent_result('之前那个操作已经过期了，再说一遍要做什么吧')
            if 'clarify' in self._expired and len(text.strip()) <= 6 \
                    and any(name in text for name in self._expired_names):
                self._expired = []
                return self.intent_result('刚才那个操作已经过期了，再说一遍要做什么吧')
        self._expired = []

        # 有等待确认的动作时，只有整句确认词才执行（「对，是卧室灯」不算）
        if self._pending is not None:
            if normalized.correction or not self._is_strict_confirm(text):
                label = (self._pending or {}).get('label') or ''
                label = label.replace('/', '、')
                self._note = f'{label}的操作已取消' if label else '刚才那个操作已取消'
                # 改口到同类设备（「客厅灯开一下」→「不对，是卧室灯」）沿用原动作
                if normalized.correction:
                    self._carry = {
                        'action': (self._pending or {}).get('action'),
                        'params': dict((self._pending or {}).get('params') or {}),
                        'domains': set((self._pending or {}).get('domains') or ()),
                    }
                self._pending = None
            else:
                return self._run_pending()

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
                        'state': state.state,
                        'state_text': state_text(state)
                      }, entities))
                }
                lines = []
                for state in entities:
                    label = state.attributes.get('friendly_name') or state.entity_id
                    unit = state.attributes.get('unit_of_measurement') or ''
                    value = state_text(state)
                    lines.append(f'{label}：{value}{unit}'.strip())
                message = '；'.join(lines) if lines else '没有找到相关设备'
                return self.intent_result(message, extra_data)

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
                        'state': entity_state,
                        'state_text': text_for(domain, entity_state)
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
                        today = weather_today()
                        for index, item in enumerate(forecast):
                            moment = weather_moment(item.get('datetime'))
                            if moment is not None:
                                date = weather_day_label(moment, today)
                            else:
                                date = '明天' if index == 0 else (
                                    '后天' if index == 1 else item.get('datetime', '')[:10])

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
                            f'{entity_name}：{text_for(domain, entity_state)}{unit}'.strip())

                return self.intent_result('\r\n'.join(result_message), {'entities': entities})

        # 统一设备控制（实体 / 区域 / 批量 / 参数）
        result = await self.device_match(text, intent, normalized)
        if result is not None:
            return result

        # 动作有了、设备没锁定：反问是哪个，下一轮点名字直接办
        result = self.clarify_action(text, intent)
        if result is not None:
            return result
        # 只有唯一候选：不用反问，直接按这个设备执行
        if self._clarify_auto:
            target, self._clarify_auto = self._clarify_auto, None
            new_text = f'{target["name"]}{ACTION_WORD.get(intent.action, "")}'
            new_intent = parse(new_text)
            new_intent.action = intent.action
            new_intent.params = dict(intent.params)
            await self.semantic.update(new_text)
            result = await self.device_match(new_text, new_intent, normalized)
            if result is not None:
                return result

        # 追问：「再亮一点」「关掉它」「声音大点」
        result = await self.follow_up_match(text, intent, normalized)
        if result is not None:
            return self.intent_result(result)

        # 天气
        result = await self.weather_match(text, intent)
        if result is not None:
            return self.intent_result(result, None, MAX_WEATHER_SPEECH_LENGTH)

        # 只读查询
        result = await self.query_match(text, intent)
        if result is not None:
            return self.intent_result(result)

        # 隐含意图：「屋里太暗了」「有点冷」
        result = await self.implied_match(text)
        if result is not None:
            return self.intent_result(result)

        # Call chat robot
        message = await self.chat_robot(text)
        return self.intent_result(message)

    async def async_forecast(self, entity_id, attributes, forecast_type='daily'):
        ''' 获取天气预报：优先走 weather.get_forecasts 服务 '''
        forecast = []
        if self.hass.services.has_service('weather', 'get_forecasts'):
            try:
                response = await self.hass.services.async_call(
                    'weather',
                    'get_forecasts',
                    {'entity_id': entity_id, 'type': forecast_type},
                    blocking=True,
                    return_response=True,
                )
                forecast = (response or {}).get(entity_id, {}).get('forecast', [])
            except Exception as err:  # noqa: BLE001 - 单个实体失败不影响其余回复
                _LOGGER.debug('读取天气预报失败 %s: %s', entity_id, err)
        if not forecast and forecast_type == 'daily':
            # 兼容仍然暴露 forecast 属性的旧实体
            forecast = attributes.get('forecast', []) or []
        return list(forecast)[:MAX_WEATHER_FORECAST]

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

        # 同一句拆出来的后段：「前门锁着吗，把门打开」里「门」承接上一段的前门
        if not states and self._last_entities:
            key = self._target_key(text)
            matched = [item for item in self._last_entities
                       if key and item.get('name') and key in item['name']]
            if len(matched) == 1:
                state = self.hass.states.get(matched[0]['id'])
                if state is not None:
                    states = [state]
            elif not matched and len(self._last_entities) == 1 and any(
                    params.get(name) is not None for name in (
                        'brightness', 'volume', 'temperature', 'position',
                        'color_temp', 'number', 'value')):
                # 「客厅灯开着吗，亮度调到30%」：只给了数值，落到上一句那台设备
                state = self.hass.states.get(self._last_entities[0]['id'])
                if state is not None:
                    states = [state]

        if not states:
            return None

        # 改口纠正：待确认被取消后，同类设备沿用原动作（「客厅灯开一下」→「不对，是卧室灯」）
        if action is None and normalized is not None and normalized.correction:
            carry = self._carry or {}
            target_domains = {state.entity_id.split('.')[0] for state in states}
            if carry.get('action') and target_domains \
                    and target_domains <= set(carry.get('domains') or ()):
                action = carry['action']
                params = dict(carry.get('params') or {})
        self._carry = None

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
            # 句子里点名的实体不受域过滤影响，否则「把前门打开，把客厅灯打开」会丢掉锁
            named = {entity.get('entity_id') for entity in self.semantic.entities}
            filtered = [state for state in states
                        if state.entity_id in named
                        or state.entity_id.split('.')[0] in domains
                        or state.entity_id.split('.')[0] in ('script', 'scene')]
            states = filtered or states

        calls = []
        speech = []
        entities = []
        danger = []
        danger_names = []
        danger_speech = []
        readonly_names = []

        for state in states:
            domain = state.entity_id.split('.')[0]
            caps = caps_of(domain)
            if caps is None or caps['readonly']:
                # 只读实体被要求控制时说清楚，别落到闲聊
                if (state.attributes.get('friendly_name') or '') in text:
                    readonly_names.append(state.attributes.get('friendly_name'))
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
                if say:
                    danger_speech.append(say)
                continue
            calls.extend(built)
            if say:
                speech.append(say)
            entities.append({
                'id': state.entity_id,
                'name': name,
                'state': state.state,
                'state_text': state_text(state)
            })

        if danger:
            label = '/'.join(danger_names)
            self._pending = {
                'calls': danger,
                'speech': danger_speech
                or [f'{label}已经准备就绪'],
                'entities': entities,
                'label': label,
                # 记下动作和域，改口纠正时判断能不能沿用
                'action': action,
                'params': dict(params),
                'domains': {call[0].split('.')[0] for call in danger},
            }
            prompt = f'要给{label}执行这个操作，说「确认」我再动'
            # 同一句里既有危险动作又有普通动作：先说已经做完的，再说要确认的
            if calls and speech:
                for service, data in calls:
                    self.call_service(service, data)
                self._last_action = action
                self.remember_entities(entities)
                return self.intent_result(
                    f'{"、".join(speech)}；{prompt}', {'entities': entities})
            return self.intent_result(prompt)

        if not calls:
            if speech:
                return self.intent_result('，'.join(speech))
            if readonly_names:
                return self.intent_result(
                    f'{"、".join(readonly_names)}只能看状态，不能控制')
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

    def _is_strict_confirm(self, text):
        ''' 只有整句就是确认词才算确认，句子里带别的信息一律不算 '''
        cleaned = text.strip(' ，,。.！!？?　')
        tails = ('一下', '吧', '呀', '啊', '哦', '呢', '嘛')
        changed = True
        while changed and cleaned:
            changed = False
            for tail in tails:
                if cleaned.endswith(tail) and len(cleaned) > len(tail):
                    cleaned = cleaned[:-len(tail)]
                    changed = True
                    break
        return cleaned in STRICT_CONFIRM

    @staticmethod
    def _target_key(text):
        ''' 去掉请求词/动作词后剩下的设备关键词（「把门打开」→「门」） '''
        key = text
        for word in REQUEST_WORDS:
            key = key.replace(word, '')
        for word, _action in ACTION_WORDS:
            key = key.replace(word, '')
        return key.strip('的了呢吗啊呀吧，。！!？? 　')

    def clarify_action(self, text, intent):
        ''' 有动作但没锁定设备：反问是哪个，并把候选记在本会话上下文 '''
        if self._clarify is not None or intent.action is None or intent.query:
            return None
        key = self._target_key(text)
        if not key:
            return None
        candidates = []
        readonly_hits = []
        for state in self.hass.states.async_all():
            domain = state.entity_id.split('.')[0]
            caps = caps_of(domain)
            name = state.attributes.get('friendly_name') or ''
            if caps is None or caps['readonly']:
                # 只读实体（传感器、天气）被要求控制
                if name and key in name:
                    readonly_hits.append(name)
                continue
            if key in name:
                candidates.append({'id': state.entity_id, 'name': name})
        if not candidates:
            if readonly_hits:
                return self.intent_result(
                    f'{"、".join(readonly_hits[:2])}只能看状态，不能控制')
            return None
        # 候选只有一个：不用反问，直接办（危险动作后面照样会要确认）
        if len(candidates) == 1:
            self._clarify_auto = candidates[0]
            return None
        all_candidates = candidates
        shown = candidates[:3]
        more = len(all_candidates) - len(shown)
        self._clarify = {
            'action': intent.action,
            'params': dict(intent.params),
            'candidates': shown,
            'all': all_candidates,
        }
        names = '、'.join(item['name'] for item in shown)
        tail = '，都不是的话说一下具体名字' if more else ''
        return self.intent_result(
            f'我不太确定你说的是哪个设备，是{names}吗{tail}？')

    def _resolve_clarify(self, text, intent):
        ''' 上一轮的反问：这轮说名字/序号/确认就接着执行 '''
        clarify = self._clarify or {}
        candidates = clarify.get('candidates') or []
        # 名字匹配要覆盖被藏起来的那几个候选
        pool = clarify.get('all') or candidates
        chosen = None
        stripped = text.strip('，。？！! ')
        order = {'一': 0, '二': 1, '三': 2, '1': 0, '2': 1, '3': 2}
        for char, position in order.items():
            if stripped in (char, f'第{char}个', f'第{char}号') \
                    and position < len(candidates):
                chosen = candidates[position]
                break
        if chosen is None:
            for item in pool:
                if item['name'] and item['name'] in text:
                    chosen = item
                    break
        if chosen is None and intent.confirm and len(candidates) == 1:
            chosen = candidates[0]
        if chosen is None:
            self._clarify = None
            return None
        self._clarify = None
        action = clarify.get('action')
        new_text = f'{chosen["name"]}{ACTION_WORD.get(action, "")}'
        new_intent = parse(new_text)
        for key, value in (clarify.get('params') or {}).items():
            new_intent.params.setdefault(key, value)
        if new_intent.action is None:
            new_intent.action = action
        return new_text, new_intent

    async def weather_match(self, text, intent=None):
        ''' 天气查询：当前 / 一周 / 周末 / 明天 / 某天 / 几点 / 白天晚上 / 指标 / 穿衣带伞 '''
        if not any(word in text for word in WEATHER_WORDS):
            return None
        # 带控制动作的句子（「把温度打开」）不是天气查询
        if intent is not None and intent.action is not None:
            return None
        # 句子里已经点名了别的设备（空调湿度、加湿器），交给设备路径
        if any(entity.get('domain') not in ('weather', None)
               for entity in self.semantic.entities):
            return None

        # 日出日落走 sun.sun
        if '日出' in text or '日落' in text:
            sun = self.hass.states.get('sun.sun')
            if sun is None:
                return None
            is_dawn = '日出' in text
            moment = weather_moment(
                sun.attributes.get('next_dawn' if is_dawn else 'next_dusk'))
            if moment is None:
                return None
            return f'{"日出" if is_dawn else "日落"}时间{weather_clock(moment)}'

        # 空气质量优先用专用传感器
        if '空气质量' in text or 'pm2.5' in text.lower():
            sensor = sensor_by_keyword(self.hass, ('空气质量', 'pm2.5', 'aqi'))
            if sensor is None:
                return '没有找到空气质量传感器，监测不到'
            unit = sensor.attributes.get('unit_of_measurement') or ''
            label = sensor.attributes.get('friendly_name') or sensor.entity_id
            return f'{label}{sensor.state}{unit}'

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
        today = weather_today()
        parts = [f'{name}{WEATHER_STATE.get(state.state, state.state)}']

        temperature = attributes.get('temperature')
        if temperature is not None:
            parts.append(f'现在{temperature}{unit}')

        apparent = attributes.get('apparent_temperature')
        if apparent is not None and ('体感' in text or '感觉' in text):
            parts.append(f'体感{apparent}{unit}')

        humidity = attributes.get('humidity')
        if humidity is not None and ('湿度' in text or '潮' in text):
            parts.append(f'湿度{humidity}%')

        if '风' in text or '阵风' in text:
            speed = attributes.get('wind_speed')
            gust = attributes.get('wind_gust_speed')
            speed_unit = attributes.get('wind_speed_unit') or ''
            direction = wind_direction(attributes.get('wind_bearing'))
            if speed is not None:
                if direction:
                    parts.append(f'{direction}风{speed}{speed_unit}')
                else:
                    parts.append(f'风速{speed}{speed_unit}')
            if gust is not None and '阵风' in text:
                parts.append(f'阵风{gust}{speed_unit}')

        metrics = (
            ('dew_point', '露点', unit),
            ('pressure', '气压', attributes.get('pressure_unit') or ''),
            ('visibility', '能见度', attributes.get('visibility_unit') or ''),
            ('cloud_coverage', '云量', '%'),
        )
        for key, label, suffix in metrics:
            if label in text and attributes.get(key) is not None:
                parts.append(f'{label}{attributes[key]}{suffix}')

        uv_index = attributes.get('uv_index')
        if ('紫外线' in text or '晒' in text) and uv_index is not None:
            parts.append(f'紫外线{uv_index}')

        # 预报范围
        forecast_type = 'daily'
        if any(word in text for word in ('几点', '什么时候', '每小时', '接下来')):
            forecast_type = 'hourly'
        elif any(word in text for word in ('白天', '晚上', '上午', '下午', '夜间')):
            forecast_type = 'twice_daily'

        daily_count = parse_day_count(text)

        weekday = parse_weekdays(text)
        want_forecast = bool(daily_count) or bool(weekday) or any(
            word in text for word in (
                '明天', '后天', '大后天', '今天', '周末', '这周', '本周', '下周',
                '未来', '预报', '带伞', '穿什么', '穿啥', '白天', '晚上',
                '上午', '下午', '夜间', '几点', '什么时候', '接下来',
                '冷不冷', '热不热'))

        if not want_forecast:
            if '雨' in text and state.state not in RAIN_STATES:
                parts.append('现在没在下雨')
            return '，'.join(parts)

        forecast = await self.async_forecast(
            state.entity_id, attributes, forecast_type)
        pairs = [(weather_moment(item.get('datetime')), item) for item in forecast]
        if not pairs:
            parts.append('没有拿到预报数据')
            return '，'.join(parts)

        picked, _ = pick_forecast(
            text, pairs, today, forecast_type, daily_count, weekday)
        if not picked:
            parts.append('没有查到这段的预报')
            return '，'.join(parts)

        ask_rain = '雨' in text or '降水' in text or '带伞' in text
        night_word = '晚上' in text or '夜间' in text
        days = []
        for moment, item in picked:
            condition = WEATHER_STATE.get(
                item.get('condition'), item.get('condition') or '')
            if forecast_type == 'hourly':
                label = weather_clock(moment)
                high, low = item.get('temperature'), None
            elif forecast_type == 'twice_daily':
                label = weather_day_label(moment, today) + ('晚上' if night_word else '白天')
                high, low = item.get('temperature'), None
            else:
                label = weather_day_label(moment, today)
                high = item.get('temperature')
                low = item.get('templow')
            message = f'{label}{condition}'
            if high is not None and low is not None:
                message += f'{high}/{low}{unit}'
            elif high is not None:
                message += f'{high}{unit}'
            probability = item.get('precipitation_probability')
            if probability is not None and (ask_rain or probability >= 40):
                message += f'降水{probability}%'
            days.append(message)

        if daily_count and len(days) < daily_count:
            parts.append(f'只查到了{len(days)}天')
        parts.extend(days)

        highs = [item.get('temperature') for _, item in picked
                 if item.get('temperature') is not None]
        lows = [item.get('templow') for _, item in picked
                if item.get('templow') is not None]
        if '带伞' in text:
            wet = any((item.get('precipitation_probability') or 0) >= 40
                      or item.get('condition') in RAIN_STATES
                      for _, item in picked)
            parts.append('记得带伞' if wet else '不用带伞')
        if '穿什么' in text or '穿啥' in text:
            advice = clothing_advice(max(highs) if highs else None)
            if advice:
                parts.append(advice)
        if '冷不冷' in text:
            if lows and min(lows) <= 5:
                parts.append('挺冷的，注意保暖')
            elif lows and min(lows) <= 12:
                parts.append('有点凉，加件外套')
            else:
                parts.append('不算冷')
        if '热不热' in text:
            if highs and max(highs) >= 30:
                parts.append('挺热的，注意防暑')
            elif highs and max(highs) >= 25:
                parts.append('有点热')
            else:
                parts.append('不算热')

        return '，'.join(parts)


    async def query_match(self, text, intent=None):
        ''' 只读查询：绝不发服务 '''
        if not is_query(text):
            return None
        # 有动作时：带请求词（帮我/请/把…）一律按控制处理，
        # 否则「在吗，帮我把灯打开」会被当成查询
        if intent is not None and intent.action is not None:
            if any(word in text for word in REQUEST_WORDS):
                return None
            asking = any(word in text for word in
                         ('吗', '没', '状态', '怎么样', '咋样', '什么', '几'))
            if not asking:
                return None
        states = []
        for entity in self.semantic.entities:
            state = self.hass.states.get(entity.get('entity_id'))
            if state is None:
                continue
            states.append(state)
        if not states:
            return None
        # 记住这轮问到的实体，便于同句后段「把门打开」直接承接
        asked = [state for state in states if (
            state.attributes.get('friendly_name') or '') in text]
        if asked:
            self.remember_entities([{
                'id': state.entity_id,
                'name': state.attributes.get('friendly_name') or state.entity_id,
            } for state in asked])

        parts = []
        for state in states[:5]:
            name = state.attributes.get('friendly_name') or state.entity_id
            unit = state.attributes.get('unit_of_measurement') or ''
            value = state_text(state)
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
    def intent_result(self, message, extra_data=None, limit=None):
        message = '' if message is None else str(message)
        if limit is None:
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
