import datetime

import ms_recognizers_suite as Recognizers
from ms_recognizers_suite import Culture


def get_number_value(number_text):
    results = Recognizers.recognize_number(number_text, Culture.Chinese)
    if not results:
        return None
    result = results[-1]
    values = list(result.resolution.values())
    if not values:
        return None
    value = values[0]
    if isinstance(value, str):
        return value
    return value[0]


def _parse_datetime(value_list, now):
    ''' 从识别结果中挑出第一个晚于当前时间的值 '''
    for value in value_list:
        if not isinstance(value, dict):
            continue
        dt_type = value.get('type')
        _value = value.get('value')
        if dt_type == 'datetime':
            try:
                parsed = datetime.datetime.strptime(_value, '%Y-%m-%d %H:%M:%S')
            except (TypeError, ValueError):
                continue
            if parsed > now:
                return parsed
        elif dt_type == 'time':
            try:
                parsed = datetime.datetime.strptime(
                    f'{now.strftime("%Y-%m-%d")} {_value}', '%Y-%m-%d %H:%M:%S')
            except (TypeError, ValueError):
                continue
            if parsed > now:
                return parsed
        elif dt_type == 'date':
            try:
                parsed = datetime.datetime.strptime(
                    f'{_value} 00:00:00', '%Y-%m-%d %H:%M:%S')
            except (TypeError, ValueError):
                continue
            if parsed > now:
                return parsed
        elif dt_type == 'duration':
            try:
                return now + datetime.timedelta(seconds=int(_value))
            except (TypeError, ValueError):
                continue
    return None


def get_calendar_datetime(time_text):
    results = Recognizers.recognize_datetime(time_text, Culture.Chinese)
    if not results:
        return None, None

    values = list(results[-1].resolution.values())
    if not values:
        return None, None
    value_list = values[0]
    # 识别库有时把 value 列表包在 {'values': [...]} 里
    if isinstance(value_list, dict):
        value_list = value_list.get('values', [])
    if not isinstance(value_list, (list, tuple)):
        value_list = [value_list]
    if not value_list:
        return None, None

    now = datetime.datetime.now()
    start = _parse_datetime(value_list, now)
    if start is None:
        return None, None

    # 结束时间固定为开始后 1 分钟
    end = start + datetime.timedelta(seconds=60)
    return (start.strftime('%Y-%m-%d %H:%M:%S'),
            end.strftime('%Y-%m-%d %H:%M:%S'))
