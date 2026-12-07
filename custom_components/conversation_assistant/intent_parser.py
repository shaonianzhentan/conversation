"""意图解析：从归一化后的文本里抽动作与参数，不认具体设备域。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# 动作词 → 归一化动作。按长度倒序匹配，长词优先（「打开」不会被「开」抢先）
ACTION_WORDS = (
    ('打开', 'on'), ('开启', 'on'), ('开一下', 'on'), ('开下', 'on'),
    ('启动', 'on'), ('通电', 'on'), ('开起来', 'on'), ('整上', 'on'),
    ('关闭', 'off'), ('关掉', 'off'), ('关上', 'off'), ('关一下', 'off'),
    ('关下', 'off'), ('停掉', 'off'), ('断电', 'off'), ('灭了', 'off'), ('收起来', 'off'),
    # 门锁专用说法（「把门锁上」「解锁大门」）
    ('上锁', 'lock'), ('锁上', 'lock'), ('锁起来', 'lock'), ('锁一下', 'lock'),
    ('解锁', 'unlock'), ('开锁', 'unlock'),
    ('切换', 'toggle'), ('反过来', 'toggle'), ('调个头', 'toggle'),
    ('调到', 'set'), ('设为', 'set'), ('设置成', 'set'), ('设成', 'set'),
    ('改成', 'set'), ('弄成', 'set'), ('开到', 'set'), ('弄到', 'set'),
    ('放到', 'set'), ('调成', 'set'), ('设到', 'set'), ('设一下', 'set'),
    ('调高', 'increase'), ('调低', 'decrease'),
    ('大声点', 'increase'), ('小声点', 'decrease'), ('大点声', 'increase'), ('小点声', 'decrease'),
    ('大一点', 'increase'), ('小一点', 'decrease'), ('大点', 'increase'), ('小点', 'decrease'),
    ('亮一点', 'increase'), ('暗一点', 'decrease'), ('亮一些', 'increase'), ('暗一些', 'decrease'),
    ('加一', 'increase'), ('减一', 'decrease'),
    ('按一下', 'press'), ('点一下', 'press'), ('按一下按钮', 'press'),
    ('触发', 'trigger'),
    ('跑一下', 'run'), ('执行', 'run'), ('激活', 'activate'),
    ('开始', 'start'), ('暂停', 'pause'), ('继续', 'resume'),
    ('回充', 'dock'), ('回去充电', 'dock'), ('回座', 'dock'), ('在哪', 'locate'),
    ('上一首', 'prev'), ('上一曲', 'prev'), ('下一首', 'next'), ('下一曲', 'next'),
    ('静音', 'mute'), ('别出声', 'mute'),
    ('播放', 'play'), ('停止', 'stop'),
    ('打开', 'on'), ('关闭', 'off'),
    ('开', 'on'), ('关', 'off'), ('停', 'stop'), ('按', 'press'),
    ('亮', 'increase'), ('暗', 'decrease'),
)
ACTION_WORDS = tuple(sorted(ACTION_WORDS, key=lambda item: len(item[0]), reverse=True))

QUERY_WORDS = ('多少', '几度', '几', '在哪', '在不在', '开了吗', '关没关', '是什么',
               '怎么样', '咋样', '啥情况', '状态', '还开着吗', '开着没', '关了没', '有人吗',
               '锁着吗', '锁了吗', '开着吗', '关着吗', '亮着吗', '在充电吗',
               '有更新吗', '报警没', '在吗', '运行吗')

CONFIRM_WORDS = ('确认', '确定', '是的', '对', '没错', '就这个', '执行吧')

MODE_WORDS = (('自动模式', 'auto'), ('制热模式', 'heat'), ('制冷模式', 'cool'),
              ('除湿模式', 'dry'), ('送风模式', 'fan_only'), ('仅送风', 'fan_only'),
              ('制冷', 'cool'), ('制热', 'heat'), ('除湿', 'dry'), ('送风', 'fan_only'),
              ('自动', 'auto'))

FAN_WORDS = (('低风', 'low'), ('中风', 'medium'), ('高风', 'high'),
             ('自动风', 'auto'), ('一档', 'low'), ('二档', 'medium'), ('三档', 'high'))

COLOR_TEMP = (('暖光', 2700), ('暖黄', 2700), ('中性光', 4000), ('自然光', 4000),
              ('冷光', 6000), ('冷白', 6000), ('白光', 6000))

DURATION_RE = re.compile(r'(\d+)\s*(小时|分钟|分|秒)')
SOURCE_RE = re.compile(r'(?:切到|切换到|切到|切|换到|source)\s*([A-Za-z0-9\-_]+)')


@dataclass
class Intent:
    action: str | None = None
    keyword: str = ''
    params: dict = field(default_factory=dict)
    query: bool = False
    confirm: bool = False
    track: str | None = None


def parse_action(text: str) -> tuple[str | None, str]:
    if not text:
        return None, ''
    for word, action in ACTION_WORDS:
        if word in text:
            return action, word
    return None, ''


def is_query(text: str) -> bool:
    return any(word in text for word in QUERY_WORDS)


def is_confirm(text: str) -> bool:
    return any(word in text for word in CONFIRM_WORDS)


def parse_params(text: str, normalized=None) -> dict:
    params = {}
    if normalized is not None:
        if normalized.step is not None:
            params['step'] = normalized.step
        if normalized.value is not None:
            params['value'] = normalized.value
        if normalized.numbers:
            params['number'] = normalized.numbers[0]

    number = params.get('number')

    # 温湿度
    if '湿度' in text:
        params['humidity'] = number
    elif '温度' in text or re.search(r'\d+\s*(?:摄氏)?度', text):
        params['temperature'] = number

    # 亮度 / 颜色
    if '亮度' in text or '亮' in text or '暗' in text:
        params['brightness'] = number if number is not None else params.get('value')
    if '颜色' in text or '色' in text:
        params['color'] = True
    for word, kelvin in COLOR_TEMP:
        if word in text:
            params['color_temp'] = kelvin
            break

    # 音量
    if '音量' in text or '声音' in text or '声' in text:
        params['volume'] = number if number is not None else params.get('value')
    if '静音' in text or '别出声' in text:
        params['mute'] = True

    # 位置（窗帘、阀门）
    if '位置' in text or '窗帘' in text or '阀' in text:
        params['position'] = number if number is not None else params.get('value')

    # 空调模式 / 风速 / 摆风
    for word, mode in MODE_WORDS:
        if word in text:
            params['mode'] = mode
            break
    for word, fan in FAN_WORDS:
        if word in text:
            params['fan_mode'] = fan
            break
    if '摆风' in text or '吹我' in text or '对着我' in text or '扫风' in text:
        params['swing_mode'] = 'on'
    if '别对着我' in text or '别吹我' in text:
        params['swing_mode'] = 'off'

    # 音源
    match = SOURCE_RE.search(text)
    if match is not None:
        params['source'] = match.group(1)

    # 播放模式
    if '随机' in text:
        params['shuffle'] = True
    if '单曲' in text:
        params['repeat'] = 'one'
    if '列表' in text or '循环' in text:
        params['repeat'] = 'all'

    # 计时
    match = DURATION_RE.search(text)
    if match is not None:
        value = int(match.group(1))
        unit = match.group(2)
        if unit == '小时':
            params['duration'] = value * 3600
        elif unit == '秒':
            params['duration'] = value
        else:
            params['duration'] = value * 60

    return params


def parse(text: str, normalized=None) -> Intent:
    action, keyword = parse_action(text)
    return Intent(
        action=action,
        keyword=keyword,
        params=parse_params(text, normalized),
        query=is_query(text),
        confirm=is_confirm(text),
    )
