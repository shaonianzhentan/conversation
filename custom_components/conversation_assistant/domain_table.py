"""域能力表：一个域能做什么、调哪个服务、支持哪些参数。

新增域只加一行，不改主流程。
"""
from __future__ import annotations


def _cap(name, services=None, params=None, dangerous=None, readonly=False):
    return {
        'name': name,
        'services': services or {},
        'params': set(params or ()),
        'dangerous': set(dangerous or ()),
        'readonly': readonly,
    }


DOMAIN_CAPS = {
    # ---- 开关类 ----
    'light': _cap('灯', {'on': 'turn_on', 'off': 'turn_off', 'toggle': 'toggle',
                        'set': 'turn_on', 'increase': 'turn_on', 'decrease': 'turn_on'},
                  ('brightness', 'color', 'color_temp', 'step', 'value')),
    'switch': _cap('开关', {'on': 'turn_on', 'off': 'turn_off', 'toggle': 'toggle'}),
    'input_boolean': _cap('开关', {'on': 'turn_on', 'off': 'turn_off', 'toggle': 'toggle'}),
    'fan': _cap('风扇', {'on': 'turn_on', 'off': 'turn_off', 'set': 'set_percentage',
                        'increase': 'set_percentage', 'decrease': 'set_percentage',
                        'toggle': 'toggle'},
                ('percentage', 'preset', 'oscillate', 'direction', 'step', 'value')),
    'humidifier': _cap('加湿器', {'on': 'turn_on', 'off': 'turn_off', 'set': 'set_humidity'},
                       ('humidity', 'mode')),
    'water_heater': _cap('热水器', {'on': 'turn_on', 'off': 'turn_off', 'set': 'set_temperature'},
                         ('temperature', 'mode')),
    'media_player': _cap('播放器', {'play': 'media_play', 'pause': 'media_pause',
                                   'stop': 'media_stop', 'prev': 'media_previous_track',
                                   'next': 'media_next_track', 'mute': 'volume_mute',
                                   'set': 'volume_set', 'on': 'turn_on', 'off': 'turn_off',
                                   'increase': 'volume_up', 'decrease': 'volume_down'},
                         ('volume', 'source', 'repeat', 'shuffle', 'step', 'value')),
    'vacuum': _cap('扫地机', {'start': 'start', 'pause': 'pause', 'stop': 'stop',
                             'dock': 'return_to_base', 'locate': 'locate'}),
    'lawn_mower': _cap('割草机', {'start': 'start_mowing', 'pause': 'pause', 'dock': 'dock'}),
    'siren': _cap('警笛', {'on': 'turn_on', 'off': 'turn_off'}, dangerous=('on',)),
    'remote': _cap('遥控器', {'on': 'turn_on', 'off': 'turn_off'}),
    'automation': _cap('自动化', {'on': 'turn_on', 'off': 'turn_off', 'trigger': 'trigger'}),
    'script': _cap('脚本', {'run': 'turn_on', 'activate': 'turn_on', 'off': 'turn_off'}),
    'scene': _cap('场景', {'activate': 'turn_on', 'on': 'turn_on'}),
    'button': _cap('按钮', {'press': 'press'}),
    'input_button': _cap('按钮', {'press': 'press'}),
    'climate': _cap('空调', {'on': 'turn_on', 'off': 'turn_off',
                             'set': 'set_temperature', 'increase': 'set_temperature',
                             'decrease': 'set_temperature'},
                    ('temperature', 'humidity', 'fan_mode', 'swing_mode', 'mode', 'step', 'value')),

    # ---- 开合类 ----
    'cover': _cap('窗帘', {'open': 'open_cover', 'close': 'close_cover',
                           'stop': 'stop_cover', 'set': 'set_cover_position',
                           'on': 'open_cover', 'off': 'close_cover',
                           'increase': 'set_cover_position', 'decrease': 'set_cover_position'},
                  ('position', 'step', 'value')),
    'valve': _cap('阀门', {'open': 'open_valve', 'close': 'close_valve',
                           'set': 'set_valve_position', 'on': 'open_valve', 'off': 'close_valve'},
                  ('position',), dangerous=('open',)),
    'lock': _cap('门锁', {'lock': 'lock', 'unlock': 'unlock'},
                 dangerous=('unlock',)),
    'alarm_control_panel': _cap('警报', {'arm_home': 'alarm_arm_home', 'arm_away': 'alarm_arm_away',
                                         'arm_night': 'alarm_arm_night', 'disarm': 'alarm_disarm',
                                         'trigger': 'alarm_trigger'},
                                dangerous=('disarm', 'trigger')),

    # ---- 数值 / 选项 / 文本 ----
    'number': _cap('数值', {'set': 'set_value', 'increase': 'set_value', 'decrease': 'set_value'},
                   ('number', 'step', 'value')),
    'input_number': _cap('数值', {'set': 'set_value', 'increase': 'set_value',
                                  'decrease': 'set_value'}, ('number', 'step', 'value')),
    'counter': _cap('计数器', {'increase': 'increment', 'decrease': 'decrement',
                               'reset': 'reset', 'set': 'set_value'}, ('number', 'value')),
    'select': _cap('选项', {'set': 'select_option'}, ('option',)),
    'input_select': _cap('选项', {'set': 'select_option'}, ('option',)),
    'text': _cap('文本', {'set': 'set_value'}, ('text',)),
    'input_text': _cap('文本', {'set': 'set_value'}, ('text',)),
    'timer': _cap('计时器', {'start': 'start', 'pause': 'pause', 'cancel': 'cancel',
                             'on': 'start', 'off': 'cancel'}, ('duration',)),
    'input_datetime': _cap('日期时间', {'set': 'set_datetime'}, ('datetime', 'time', 'date')),
    'date': _cap('日期', {'set': 'set_value'}, ('date',)),
    'time': _cap('时间', {'set': 'set_value'}, ('time',)),
    'datetime': _cap('日期时间', {'set': 'set_value'}, ('datetime',)),

    # ---- 只读 ----
    'sensor': _cap('传感器', readonly=True),
    'binary_sensor': _cap('传感器', readonly=True),
    'person': _cap('人员', readonly=True),
    'device_tracker': _cap('位置', readonly=True),
    'zone': _cap('区域', readonly=True),
    'weather': _cap('天气', readonly=True),
    'camera': _cap('摄像头', readonly=True),
    'update': _cap('更新', readonly=True),
    'image': _cap('图像', readonly=True),
    'event': _cap('事件', readonly=True),
    'air_quality': _cap('空气质量', readonly=True),
    'geo_location': _cap('位置', readonly=True),
    'group': _cap('分组', readonly=True),
    'sun': _cap('太阳', readonly=True),
    'schedule': _cap('日程', readonly=True),
    'todo': _cap('待办', {'set': 'add_item'}),
    'notify': _cap('通知', {'set': 'send_message'}),
    'calendar': _cap('日历', {'set': 'create_event'}),
}

# 域的中文别名（无实体名时用，「灯全关」「窗帘拉上」）
DOMAIN_ALIAS = {
    '灯': 'light', '照明': 'light', '灯光': 'light',
    '开关': 'switch', '插座': 'switch',
    '窗帘': 'cover', '遮光帘': 'cover', '卷帘': 'cover', '纱帘': 'cover',
    '风扇': 'fan', '电扇': 'fan',
    '空调': 'climate', '冷气': 'climate',
    '加湿器': 'humidifier',
    '热水器': 'water_heater',
    '播放器': 'media_player', '音响': 'media_player',
    '扫地机': 'vacuum', '扫地机器人': 'vacuum',
    '割草机': 'lawn_mower',
    '警笛': 'siren',
    '遥控器': 'remote',
    '自动化': 'automation',
    '脚本': 'script',
    '场景': 'scene',
    '按钮': 'button',
    '阀门': 'valve', '水阀': 'valve', '燃气阀': 'valve',
    '门锁': 'lock',
    '警报': 'alarm_control_panel',
    '计时器': 'timer', '定时器': 'timer',
    '计数器': 'counter',
}

# 批量控制默认放开的域
CONTROLLABLE_DOMAINS = (
    'light', 'switch', 'fan', 'cover', 'climate', 'media_player',
    'input_boolean', 'humidifier', 'water_heater',
)

# 铭牌上的域中文名（播报用）
DOMAIN_NAMES = {domain: caps['name'] for domain, caps in DOMAIN_CAPS.items()}


def caps_of(domain):
    return DOMAIN_CAPS.get(domain)


def domain_by_alias(text):
    ''' 找出句子里提到的域别名，返回 domain 列表（长词优先） '''
    found = []
    for word in sorted(DOMAIN_ALIAS, key=len, reverse=True):
        domain = DOMAIN_ALIAS[word]
        if word in text and domain not in found:
            found.append(domain)
    return found


def domain_name(domain):
    return DOMAIN_NAMES.get(domain, domain)
