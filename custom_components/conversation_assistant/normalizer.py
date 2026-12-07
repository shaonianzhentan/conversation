"""口语归一化：把用户的口语说法压成便于匹配的短句。

原则：只做「不改语义」的瘦身；任何可能改变语义的步骤（程度词、否定、纠错、
同音替换）都把痕迹留在 Normalized.notes 里，方便线上排查误判。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---- 同音 / ASR 白名单（安全直替，不需要额外判断） ----
ASR_MAP = (
    ('小艾', '小爱'),
    ('小挨', '小爱'),
    ('小杜', '小度'),
    ('小肚', '小度'),
    ('光闭', '关闭'),
    ('开瞪', '开灯'),
    ('关瞪', '关灯'),
    ('客庭', '客厅'),
    ('克厅', '客厅'),
    ('卧式', '卧室'),
    ('我室', '卧室'),
    ('窗连', '窗帘'),
    ('床帘', '窗帘'),
    ('温读', '温度'),
    ('空条', '空调'),
    ('加湿气', '加湿器'),
    ('热谁器', '热水器'),
)

# ---- 客套 / 请求前缀，整词删除（按长度倒序） ----
# 开头问候语：只删句首，避免把「电视在不在」里的「在不在」吃掉
GREETING_PREFIX = ('在吗', '在不在', '你好', '小助手', '嗨')
# 问候语后面只剩这些语气词时，整句当问候保留
GREETING_TAIL = ('呀', '啊', '呢', '哦', '嘛', '吧', '哈', '喽', '哇')

POLITE = (
    '可以帮我', '可不可以', '你帮我', '请帮我', '帮我', '给我',
    '麻烦你', '麻烦', '劳驾', '帮忙', '能不能', '请',
)

# ---- 填充词 ----
FILLERS = ('那个', '这个', '然后', '就是', '嗯', '呃', '额')

# ---- 句尾语气词（不含「了」，避免吃掉「写完了」这类文本内容） ----
TAIL_TONES = ('啊', '呀', '吧', '呢', '嘛', '啦', '呗', '哈', '哦', '噢', '诶', '欸', '唉')

CANCEL_WORDS = ('算了', '不用了', '取消', '当我没说', '不要了')
NEGATION_RE = re.compile(r'(别|不要|不用|甭)')

# ---- 中文数字 ----
CN_NUM = {'零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3,
          '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
CN_UNIT = {'十': 10, '百': 100, '千': 1000}
CN_SEQ_RE = re.compile(
    r'[零〇一二两三四五六七八九十百千]{1,6}(?=(?:摄氏度|度|%|％|分|秒|小时|档))')

# ---- 程度词 → 相对步长（按长度倒序匹配） ----
DEGREE = (
    ('稍微多一点', 15), ('多一点点', 5), ('稍微多', 15), ('多一点', 15),
    ('一点点', 5), ('一丢丢', 5), ('一丁点', 5),
    ('稍微', 5), ('略微', 5), ('一点', 10), ('一些', 10),
    ('大很多', 30), ('小很多', 30), ('很多', 30),
    ('多点', 20), ('大点', 20), ('小点', 20),
)

# ---- 绝对值（按长度倒序匹配） ----
ABSOLUTE = (
    ('开到最大', 100), ('拉满', 100), ('全开', 100),
    ('最亮', 100), ('最暗', 1), ('最大', 100), ('最小', 0),
    ('一半', 50), ('大半', 70), ('小半', 30),
    ('一成', 10), ('两成', 20), ('三成', 30), ('四成', 40), ('五成', 50),
    ('六成', 60), ('七成', 70), ('八成', 80), ('九成', 90),
)

PUNCT = ' 。，、＇：∶；?‘’“”〝〞ˆˇ﹕︰﹔﹖﹑·¨….¸;！´？！～—ˉ｜‖＂〃｀@﹫¡¿﹏﹋﹌︴々﹟#﹩$﹠&﹪%*﹡﹢﹦﹤‐￣¯―﹨ˆ˜﹍﹎+=<＿_-\\ˇ~﹉﹊（）〈〉‹›﹛﹜『』〖〗［］《》〔〕{}「」【】︵︷︿︹︽﹁﹃︻︶︸﹀︺︾ˉ﹂﹄︼'


@dataclass
class Normalized:
    raw: str = ''
    text: str = ''
    negated: bool = False
    cancel: bool = False
    correction: str | None = None
    step: int | None = None
    direction: str | None = None
    value: int | None = None
    numbers: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def cn_to_int(seq: str) -> int | None:
    ''' 中文数字转整数，支持「二十六」「一百」「十五」「两百」 '''
    if not seq:
        return None
    total = 0
    section = 0
    number = 0
    for char in seq:
        if char in CN_NUM:
            number = CN_NUM[char]
        elif char in CN_UNIT:
            unit = CN_UNIT[char]
            if number == 0:
                number = 1
            section += number * unit
            number = 0
        else:
            return None
    return total + section + number


def _strip_tones(text: str) -> str:
    changed = True
    while changed:
        changed = False
        for tone in TAIL_TONES:
            if text.endswith(tone) and len(text) > len(tone):
                text = text[:-len(tone)]
                changed = True
    return text


def normalize(raw: str) -> Normalized:
    result = Normalized(raw=raw or '')
    text = (raw or '').strip(PUNCT)
    if not text:
        return result

    # 0. 必要修饰词先记下来（「别开灯」里的「别」后面还要用）
    negated = NEGATION_RE.search(text) is not None

    # 1. ASR 白名单同音替换
    for key, value in ASR_MAP:
        if key in text:
            text = text.replace(key, value)
            result.notes.append(f'asr:{key}->{value}')

    # 2. 纠错：「不是客厅是卧室」「不对，是卧室」「我是说卧室」
    correction = None
    match = re.search(r'不是(.*?)[，,、]*(?:而是|是)(.+)$', text)
    if match is not None:
        correction = match.group(2).strip()
    else:
        match = re.search(r'(?:不对|错了|我是说)[，,、]*(.+)$', text)
        if match is not None:
            correction = match.group(1).strip()
    if correction:
        result.correction = correction
        result.notes.append('correction')
        text = correction

    # 3. 取消
    if any(word in text for word in CANCEL_WORDS):
        result.cancel = True
        result.text = ''
        result.notes.append('cancel')
        return result

    # 4. 开头的问候语（「在吗，帮我把灯打开」）
    for word in GREETING_PREFIX:
        if text.startswith(word):
            rest = text[len(word):].lstrip('，,。！!？? 　')
            # 只剩语气词就别删，否则「你好呀」会变成「呀」
            if rest and rest not in GREETING_TAIL:
                text = rest
            break

    # 4b. 客套 / 请求前缀
    for word in POLITE:
        if word in text:
            text = text.replace(word, '')

    # 5. 填充词
    for word in FILLERS:
        if word in text:
            text = text.replace(word, '')

    # 6. 口吃 / 重复字（只折叠动作字，避免误伤实体名）
    text = re.sub(r'(开|关|停|按|走|跑|弄|放|拉|调){2,}', r'\1', text)

    # 7. 程度词 → 步长（同时记住方向，供「声音小点」这类无动词句子用）
    for word, step in DEGREE:
        if word in text:
            result.step = step
            if any(char in word for char in ('小', '低', '暗', '弱', '轻', '少')):
                result.direction = 'down'
            elif any(char in word for char in ('大', '高', '亮', '强', '响', '多')):
                result.direction = 'up'
            text = text.replace(word, '', 1)
            result.notes.append(f'step:{word}={step}')
            break

    # 8. 绝对值
    for word, value in ABSOLUTE:
        if word in text:
            result.value = value
            text = text.replace(word, '', 1)
            result.notes.append(f'value:{word}={value}')
            break

    # 9. 中文数字 → 阿拉伯数字（仅在数值位置）
    def _replace_cn(match_obj):
        number = cn_to_int(match_obj.group())
        return '' if number is None else str(number)

    text = CN_SEQ_RE.sub(_replace_cn, text)

    # 10. 否定（纠错后的文本可能已经不含否定）
    if NEGATION_RE.search(text):
        negated = True

    # 11. 句尾语气词
    text = _strip_tones(text)
    text = text.strip(PUNCT)

    result.text = text
    result.negated = negated and not result.cancel
    result.numbers = [int(item) for item in re.findall(r'\d+', text)]
    return result
