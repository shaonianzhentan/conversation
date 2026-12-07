"""实体状态的中文说法。

语音播报不能把 `locked`、`heat_cool`、`not_home` 这种原始状态念出来，
这里按「域 → 状态」和 `device_class` 做一层翻译，查不到时回落到通用表，
再查不到才原样返回。
"""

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
    'windy-variant': '很大风',
}

# 通用状态（跨域兜底）
STATE_TEXT = {
    'on': '开着',
    'off': '关着',
    'home': '在家',
    'not_home': '不在家',
    'unavailable': '离线',
    'unknown': '未知',
    'none': '未知',
    'idle': '空闲',
    'playing': '播放中',
    'paused': '已暂停',
    'open': '开着',
    'closed': '关着',
    'opening': '打开中',
    'closing': '关闭中',
    'locked': '已上锁',
    'unlocked': '已解锁',
    'active': '进行中',
    'disabled': '已停用',
    'standby': '待机',
    'buffering': '缓冲中',
}

# 按域细化（优先于通用表）
DOMAIN_STATE_TEXT = {
    'light': {'on': '开着', 'off': '关着'},
    'switch': {'on': '开着', 'off': '关着'},
    'input_boolean': {'on': '开着', 'off': '关着'},
    'fan': {'on': '开着', 'off': '关着'},
    'humidifier': {'on': '开着', 'off': '关着'},
    'siren': {'on': '响着', 'off': '没响'},
    'remote': {'on': '开着', 'off': '关着'},
    'plug': {'on': '通电', 'off': '断电'},
    'lock': {
        'locked': '已上锁', 'unlocked': '已解锁', 'locking': '上锁中',
        'unlocking': '解锁中', 'jammed': '卡住了', 'open': '门开着',
        'opening': '开锁中', 'closing': '关锁中',
    },
    'cover': {
        'open': '已打开', 'closed': '已关闭', 'opening': '正在打开',
        'closing': '正在关闭', 'stopped': '已停止',
    },
    'valve': {
        'open': '已打开', 'closed': '已关闭', 'opening': '正在打开',
        'closing': '正在关闭', 'stopped': '已停止',
    },
    'media_player': {
        'playing': '正在播放', 'paused': '已暂停', 'idle': '空闲',
        'off': '已关机', 'on': '开着', 'standby': '待机',
        'buffering': '缓冲中', 'playing_muted': '播放中（静音）',
    },
    'climate': {
        'off': '已关闭', 'heat': '制热', 'cool': '制冷', 'heat_cool': '自动',
        'auto': '自动', 'dry': '除湿', 'fan_only': '送风',
    },
    'water_heater': {
        'off': '已关闭', 'on': '开着', 'eco': '节能模式', 'electric': '电加热',
        'gas': '燃气加热', 'heat_pump': '热泵', 'high_demand': '高功率',
        'performance': '强力模式',
    },
    'vacuum': {
        'cleaning': '清扫中', 'docked': '在充电座', 'paused': '已暂停',
        'idle': '待机', 'returning': '回充中', 'error': '故障',
        'on': '清扫中', 'off': '已关闭',
    },
    'lawn_mower': {
        'mowing': '割草中', 'docked': '在充电座', 'paused': '已暂停',
        'returning': '返回中', 'error': '故障', 'idle': '待机',
    },
    'alarm_control_panel': {
        'disarmed': '已撤防', 'armed_home': '在家布防', 'armed_away': '离家布防',
        'armed_night': '夜间布防', 'armed_vacation': '度假布防',
        'armed_custom_bypass': '自定义布防', 'arming': '布防中',
        'disarming': '撤防中', 'pending': '等待中', 'triggered': '已触发',
    },
    'timer': {'active': '计时中', 'idle': '空闲', 'paused': '已暂停'},
    'automation': {'on': '已启用', 'off': '已停用'},
    'script': {'on': '运行中', 'off': '空闲'},
    'scene': {'scening': '已激活'},
    'person': {'home': '在家', 'not_home': '不在家', 'unknown': '位置未知'},
    'device_tracker': {'home': '在家', 'not_home': '不在家'},
    'sun': {'above_horizon': '已升起', 'below_horizon': '已落下'},
    'update': {'on': '有更新', 'off': '已是最新'},
    'camera': {'idle': '待机', 'recording': '录制中', 'streaming': '推流中'},
    'calendar': {'on': '有日程', 'off': '没日程'},
    'schedule': {'on': '生效中', 'off': '未生效'},
    'button': {'unknown': '待按下', 'unavailable': '离线'},
    'weather': WEATHER_STATE,
}

# 二元传感器按 device_class 区分说法
BINARY_DEVICE_CLASS = {
    'door': ('开着', '关着'),
    'window': ('开着', '关着'),
    'garage_door': ('开着', '关着'),
    'opening': ('开着', '关着'),
    'lock': ('未上锁', '已上锁'),
    'motion': ('有人移动', '没人'),
    'occupancy': ('有人', '没人'),
    'presence': ('有人', '没人'),
    'moisture': ('在漏水', '没漏水'),
    'smoke': ('有烟', '没烟'),
    'carbon_monoxide': ('有一氧化碳', '正常'),
    'gas': ('有燃气', '正常'),
    'safety': ('不安全', '安全'),
    'tamper': ('被拆动过', '正常'),
    'vibration': ('在震动', '静止'),
    'sound': ('有声音', '安静'),
    'battery': ('电量低', '电量正常'),
    'battery_charging': ('正在充电', '没充电'),
    'plug': ('已插入', '已拔出'),
    'power': ('有电', '没电'),
    'problem': ('有问题', '正常'),
    'connectivity': ('在线', '离线'),
    'running': ('运行中', '已停止'),
    'update': ('有更新', '已是最新'),
    'heat': ('过热', '正常'),
    'cold': ('过冷', '正常'),
    'light': ('有光', '没光'),
    'doorbell': ('有人按铃', '没人按铃'),
}


def text_for(domain, value, device_class=None):
    ''' 把原始状态翻成中文 '''
    if value is None:
        return ''
    key = str(value)
    if domain == 'binary_sensor' and device_class in BINARY_DEVICE_CLASS:
        pair = BINARY_DEVICE_CLASS[device_class]
        if key == 'on':
            return pair[0]
        if key == 'off':
            return pair[1]
        return STATE_TEXT.get(key, key)
    mapping = DOMAIN_STATE_TEXT.get(domain) or {}
    if key in mapping:
        return mapping[key]
    return STATE_TEXT.get(key, key)


def state_text(state):
    ''' 传入 HA State，返回中文状态 '''
    if state is None:
        return ''
    domain = state.entity_id.split('.', 1)[0]
    attributes = getattr(state, 'attributes', None) or {}
    return text_for(domain, getattr(state, 'state', None), attributes.get('device_class'))


def item_text(item):
    ''' 传入 semantic 里的实体字典（含 domain/state） '''
    if item is None:
        return ''
    return text_for(item.get('domain'), item.get('state'))
