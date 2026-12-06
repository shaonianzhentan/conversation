import logging
import re
import time

from homeassistant.core import split_entity_id
from homeassistant.helpers import area_registry, entity_registry
from homeassistant.util import dt as dt_util

from .util import create_matcher

_LOGGER = logging.getLogger(__name__)

# 状态全量快照缓存时间（秒），避免每句话都遍历所有实体
STATE_CACHE_TTL = 2.0
# 别名缓存时间（秒），registry 改动后最多 5 秒生效
ALIAS_CACHE_TTL = 5.0
# 名称/别名倒排索引缓存时间（秒）
INDEX_CACHE_TTL = 5.0

# 一句话里多个区域的分隔符
AREA_SPLIT_RE = re.compile(r'和|、|还有|以及|跟|,|，')


class Semantic():

    def __init__(self, hass):
        self.hass = hass
        self.entity_registry = entity_registry.async_get(hass)
        self.area_registry = area_registry.async_get(hass)
        self.states = []
        self.entities = []
        self.extra_entities = []
        self.areas = []
        self.area_list = []
        self._states_cache = None
        self._areas_cache = None
        self._alias_cache = {}
        self._index_cache = None
        self._domains = set()

    # cache data
    async def update(self, text):
        entities = []
        self.areas = []
        # all state
        self.states = self._all_states()
        # 先确保索引与 domain 集合已建立
        self._name_index()

        # 完全匹配到 domain
        if text and text in self._domains:
            return (0, text)

        # 用倒排索引找出命令里出现的实体（名称 / 别名）
        matched_ids = self.lookup(text)
        for entity_id in matched_ids:
            state = self.hass.states.get(entity_id)
            if state is None:
                continue
            friendly_name = state.attributes.get('friendly_name')
            if friendly_name is None or friendly_name == '':
                continue
            entities.append({
                'domain': split_entity_id(entity_id)[0],
                'entity_id': entity_id,
                'entity_name': friendly_name,
                'state': state.state,
                '_changed': state.last_changed or state.last_updated,
            })

        # all area
        self.area_list = self._all_areas()
        for item in self.area_list:
            if item.name in text:
                self.areas.append(item.name)

        # 名称长的优先，匹配过的名字从命令里删掉，避免「客厅灯」被「灯」重复占用
        entities.sort(reverse=True, key=lambda x: len(x['entity_name']))
        tmp_text = text
        for index, entity in enumerate(entities):
            entity_name = entity['entity_name']
            if entity_name in tmp_text:
                tmp_text = tmp_text.replace(entity_name, '')
            else:
                # 只命中别名时也要保留，并把别名从命令里剔除
                alias = self.aliases_in(entity['entity_id'], tmp_text)
                if alias:
                    tmp_text = tmp_text.replace(alias, '')
                else:
                    entities[index] = None
        entities = list(filter(lambda x: x is not None, entities))
        for entity in entities:
            entity.pop('_changed', None)
        self.entities = entities
        self.extra_entities = list(map(lambda state: {
            'id': state['entity_id'],
            'name': state['entity_name'],
            'state': state['state']
        }, self.entities))

    def get_entities_by_domain(self, domain):
        ''' 获取实体 '''
        return list(filter(
            lambda state: split_entity_id(state.entity_id)[0] == domain,
            self._all_states()))

    # 获取别名
    def get_aliases(self, entity_id):
        now = time.monotonic()
        cached = self._alias_cache.get(entity_id)
        if cached is not None and cached[0] > now:
            return cached[1]
        _list = []
        entity = self.entity_registry.async_get(entity_id)
        if entity is not None:
            if entity.entity_category or entity.hidden:
                # Skip configuration/diagnostic/hidden entities
                self._alias_cache[entity_id] = (now + ALIAS_CACHE_TTL, [])
                return []

            if entity.aliases:
                for alias in entity.aliases:
                    _list.append(str(alias))
        self._alias_cache[entity_id] = (now + ALIAS_CACHE_TTL, _list)
        return _list

    # 完全匹配
    def in_aliases(self, entity_id, name) -> bool:
        return any(name in alias for alias in self.get_aliases(entity_id))

    # 模糊匹配
    def aliases_in(self, entity_id, name):
        for alias in self.get_aliases(entity_id):
            if alias in name:
                return alias
        return None

    # 完全匹配
    def equal_aliases(self, entity_id, name) -> bool:
        return self.get_aliases(entity_id).count(name) > 0

    def _all_states(self):
        ''' 带短缓存的全部状态快照 '''
        now = time.monotonic()
        if self._states_cache is not None and self._states_cache[0] > now:
            return self._states_cache[1]
        arr = list(self.hass.states.async_all())
        # 最近变化的实体排在前面，优先匹配
        arr.sort(
            reverse=True,
            key=lambda x: x.last_changed or x.last_updated or dt_util.utc_from_timestamp(0))
        self._states_cache = (now + STATE_CACHE_TTL, arr)
        return arr

    def _all_areas(self):
        now = time.monotonic()
        if self._areas_cache is not None and self._areas_cache[0] > now:
            return self._areas_cache[1]
        areas = list(self.area_registry.async_list_areas())
        self._areas_cache = (now + STATE_CACHE_TTL, areas)
        return areas

    def _name_index(self):
        ''' 名称 / 别名 → entity_id 倒排索引 '''
        now = time.monotonic()
        if self._index_cache is not None and self._index_cache[0] > now:
            return self._index_cache[1]
        index = {}
        domains = set()
        for state in self._all_states():
            entity_id = state.entity_id
            domains.add(split_entity_id(entity_id)[0])
            name = state.attributes.get('friendly_name')
            if name:
                index.setdefault(name, set()).add(entity_id)
            for alias in self.get_aliases(entity_id):
                if alias:
                    index.setdefault(alias, set()).add(entity_id)
        self._domains = domains
        self._index_cache = (now + INDEX_CACHE_TTL, index)
        return index

    def lookup(self, text):
        ''' 找出命令里出现的实体 id '''
        if not text:
            return set()
        index = self._name_index()
        matched = set()
        for key, entity_ids in index.items():
            if key and key in text:
                matched.update(entity_ids)
        return matched

    async def ensure_states(self):
        ''' 确保 self.states / area_list / domains 已初始化 '''
        if not self.states:
            self.states = self._all_states()
        if not self.area_list:
            self.area_list = self._all_areas()
        if not self._domains:
            self._name_index()

    # match entity name
    async def find_entity(self, text):
        if not text:
            return None
        await self.ensure_states()
        best = None
        for entity_id in self.lookup(text):
            state = self.hass.states.get(entity_id)
            if state is None:
                continue
            friendly_name = state.attributes.get('friendly_name')
            if not friendly_name:
                continue
            if best is None or len(friendly_name) > len(best['entity_name']):
                best = {
                    'domain': split_entity_id(entity_id)[0],
                    'entity_id': entity_id,
                    'entity_name': friendly_name,
                    'state': state.state
                }
        return best

    # match entity name
    async def find_entity_multiple(self, text):
        _LOGGER.debug('[find_entity_multiple] %s', text)
        if not text:
            return []
        await self.ensure_states()
        arr = []
        for entity_id in self.lookup(text):
            state = self.hass.states.get(entity_id)
            if state is None:
                continue
            friendly_name = state.attributes.get('friendly_name')
            if not friendly_name:
                continue
            arr.append({
                'domain': split_entity_id(entity_id)[0],
                'id': entity_id,
                'name': friendly_name,
                'state': state.state
            })
        arr.sort(reverse=True, key=lambda x: len(x['name']))
        tmp_text = text
        for index, entity in enumerate(arr):
            entity_name = entity['name']
            alias = self.aliases_in(entity['id'], tmp_text)
            if entity_name in tmp_text:
                tmp_text = tmp_text.replace(entity_name, '')
            elif alias:
                tmp_text = tmp_text.replace(alias, '')
            else:
                arr[index] = None
        return list(filter(lambda x: x is not None, arr))

    # match entity name
    async def find_entity_name(self, name):
        if not name:
            return None
        await self.ensure_states()

        # 意图脚本（数量少，单独遍历）
        for state in self.hass.states.async_all('script'):
            entity_id = state.entity_id
            attributes = state.attributes
            friendly_name = attributes.get('friendly_name')
            if not friendly_name:
                continue
            extra_data = attributes.get('extra_data')
            reply = attributes.get('reply')
            intents = attributes.get('intents', [])

            # 使用别名定义意图脚本
            if '意图脚本' in friendly_name and len(intents) == 0:
                intents = self.get_aliases(entity_id)

            for match_text in intents:
                match = create_matcher(match_text).match(name)
                if match is not None:
                    return {
                        'domain': 'script',
                        'entity_id': entity_id,
                        'entity_name': friendly_name,
                        'extra_data': extra_data,
                        'reply': reply,
                        'slots': {key: value for key, value in match.groupdict().items()}
                    }

            cmd = friendly_name.split('=')
            if name in cmd:
                return {
                    'domain': 'script',
                    'entity_id': entity_id,
                    'entity_name': friendly_name,
                    'extra_data': extra_data,
                    'reply': reply
                }

        # 精确匹配名称 / 别名
        arr = []
        for entity_id in self._name_index().get(name, set()):
            state = self.hass.states.get(entity_id)
            if state is None:
                continue
            attributes = state.attributes
            friendly_name = attributes.get('friendly_name')
            if not friendly_name:
                continue
            arr.append({
                'domain': split_entity_id(entity_id)[0],
                'entity_id': entity_id,
                'entity_name': friendly_name,
                'state': state.state,
                'unit': attributes.get('unit_of_measurement', '')
            })
        if arr:
            arr.sort(reverse=True, key=lambda x: x['entity_name'])
            return arr

    # match entity name
    async def find_entity_like(self, key):
        if not key:
            return None
        await self.ensure_states()
        for name, entity_ids in self._name_index().items():
            if key in name:
                for entity_id in entity_ids:
                    state = self.hass.states.get(entity_id)
                    if state is None:
                        continue
                    friendly_name = state.attributes.get('friendly_name')
                    if not friendly_name:
                        continue
                    return {
                        'domain': split_entity_id(entity_id)[0],
                        'entity_id': entity_id,
                        'entity_name': friendly_name
                    }

    async def get_area(self, name):
        await self.ensure_states()
        for item in self.area_list:
            if item.name == name:
                return item

    async def findAll_entity(self, area, word=None):
        arr = []
        if area is not None:
            obj = await self.get_area(area.get('area_name'))
            if obj is not None:
                if word is None:
                    words = area.get('area_words') or ('', '', '')
                    word = (words[2] or '').strip('的 ')
                entities = entity_registry.async_entries_for_area(
                    self.entity_registry, obj.id)
                for entity in entities:
                    entity_id = entity.entity_id
                    state = self.hass.states.get(entity_id)
                    if state is None:
                        continue
                    friendly_name = state.attributes.get('friendly_name')
                    if friendly_name is None or friendly_name == '':
                        continue
                    if word in friendly_name or self.in_aliases(entity_id, word):
                        arr.append({
                            'domain': split_entity_id(entity_id)[0],
                            'id': entity_id,
                            'name': friendly_name,
                            'state': state.state
                        })
        return arr

    # match area
    async def find_area(self, text):
        if not text:
            return None
        await self.ensure_states()
        area = ''
        entity = None
        words = None

        # 区域名可能互相包含（客厅 / 小客厅），按长度倒序，长名优先
        matched_areas = sorted(
            (item.name for item in self.area_list if item.name and item.name in text),
            key=len,
            reverse=True,
        )
        if matched_areas:
            words = self.parser_match(
                text, '|'.join(re.escape(name) for name in matched_areas))
            if words is not None:
                area = words[1]
                entity_name = (words[2] or '').strip('的 ')
                if entity_name:
                    entity = await self.find_entity(entity_name)
        else:
            entity = await self.find_entity(text)

        if entity is not None:
            return {
                'area_name': area,
                'area_words': words,
                **entity
            }

        if area != '':
            return {
                'area_name': area,
                'area_words': words
            }

    async def find_areas(self, text):
        ''' 一句话里的多个区域，如「客厅和卧室的灯」 '''
        if not text:
            return []
        results = []
        seen = set()
        for segment in AREA_SPLIT_RE.split(text):
            if not segment:
                continue
            area = await self.find_area(segment)
            if area is None:
                continue
            name = area.get('area_name')
            if not name or name in seen:
                continue
            seen.add(name)
            results.append(area)
        return results

    def parser_match(self, text, find):
        if not text or not find:
            return None
        matchObj = re.match(rf'(.*)({find})(.*)', text)
        if matchObj is not None:
            result = (matchObj.group(1), matchObj.group(2), matchObj.group(3))
            _LOGGER.debug(result)
            return result
