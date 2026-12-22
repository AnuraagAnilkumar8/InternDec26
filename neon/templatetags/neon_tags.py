import json
from datetime import datetime, timezone

from django import template
from django.utils.html import format_html

register = template.Library()


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


def format_value(spec, value):
    if value is None or value == '' or value == []:
        return ''
    kind = spec['kind']
    if kind == 'enum':
        cap = spec.get('enum', {}).get(str(value), {}).get('caption')
        return f'{cap} ({value})' if cap else str(value)
    if kind == 'enum_array' and isinstance(value, list):
        return ', '.join(spec.get('enum', {}).get(str(v), {}).get('caption', str(v)) for v in value)
    if spec.get('type') == 'timestamp_t' and isinstance(value, int):
        try:
            dt = datetime.fromtimestamp(value / 1000, tz=timezone.utc)
            return dt.strftime('%Y-%m-%d %H:%M:%S UTC')
        except (OverflowError, OSError, ValueError):
            return str(value)
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


@register.simple_tag
def fmt(spec, obj):
    return format_value(spec, getattr(obj, spec['field'], None))


@register.simple_tag
def req_badge(requirement):
    """Requirement level as icon + word (colour is never the only signal)."""
    icons = {'required': ('req', '◆', 'Required'), 'recommended': ('rec', '◇', 'Recommended'),
             'optional': ('opt', '·', 'Optional')}
    cls, glyph, word = icons.get(requirement, icons['optional'])
    return format_html('<span class="req req-{}"><span aria-hidden="true">{}</span> {}</span>', cls, glyph, word)


@register.filter
def count_noun(n, forms):
    """{{ n|count_noun:"entry,entries" }} -> "1 entry" / "3 entries"."""
    one, _, many = forms.partition(',')
    try:
        n_int = int(n)
    except (TypeError, ValueError):
        n_int = 0
    return f'{n} {one if n_int == 1 else (many or one + "s")}'
