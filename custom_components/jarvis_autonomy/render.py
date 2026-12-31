"""Render trusted, administrator-authored templates with HA's own Jinja environment."""
from __future__ import annotations

import json
from homeassistant.helpers.template import Template

MAX_TEMPLATE = 15000
MAX_RENDERED = 3000


class PromptRenderError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


async def async_render_prompt(hass, template, variables) -> str:
    if not isinstance(template, str) or not 0 < len(template.strip()) <= MAX_TEMPLATE:
        raise PromptRenderError("template_invalid")
    if not isinstance(variables, dict) or len(variables) > 32:
        raise PromptRenderError("template_invalid")
    if len(json.dumps(variables, ensure_ascii=False, allow_nan=False).encode()) > 4096:
        raise PromptRenderError("template_invalid")
    # Only one namespace is injectable; HA functions cannot be overridden.
    scope = {"variables": variables}
    renderer = Template(template, hass)
    # HA uses this check for expensive templates. It is not a security
    # boundary: only administrator-authored templates are permitted.
    if await renderer.async_render_will_timeout(0.25, variables=scope, strict=True):
        raise PromptRenderError("template_expensive")
    result = renderer.async_render(variables=scope, parse_result=False, strict=True).strip()
    if not 0 < len(result) <= MAX_RENDERED:
        raise PromptRenderError("template_length")
    return result
