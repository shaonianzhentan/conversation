"""语音小助手诊断信息"""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .manifest import manifest


def _redact(value: str | None) -> str | None:
    """凭据类配置只显示是否已配置"""
    if not value:
        return None
    return '***'


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    options = dict(entry.options)
    options['haier_user_id'] = _redact(options.get('haier_user_id'))
    options['haier_device_id'] = _redact(options.get('haier_device_id'))
    return {
        'version': manifest.version,
        'options': options,
        'entity_count': len(hass.states.async_all()),
    }
