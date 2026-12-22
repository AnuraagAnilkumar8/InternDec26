"""
OCSF record validation.

Works on plain dictionaries keyed by OCSF attribute names, so the same rules
apply whether data comes from a form, the JSON API, or a pasted OCSF event.

Each problem is an *issue*::

    {'path': 'user.name', 'field': 'name', 'level': 'error'|'warning',
     'code': 'required', 'message': '...'}

Errors block saving ("damage"); warnings are advice ("empty recommended field").
"""
from __future__ import annotations

import re
from functools import lru_cache

from . import registry

EMPTY = (None, '', [], {})


def is_empty(value) -> bool:
    return any(value is e or value == e for e in EMPTY) if not isinstance(value, bool) else False


@lru_cache(maxsize=512)
def _rx(pattern):
    return re.compile(pattern)


def _issue(path, field, level, code, message):
    return {'path': path, 'field': field, 'level': level, 'code': code, 'message': message}


def check_scalar(spec: dict, value, path: str):
    """Type / format / enum checks for one non-empty scalar value."""
    base = spec.get('base_type')
    caption = spec['caption']
    if spec.get('enum') is not None and spec['kind'] in ('enum', 'enum_array'):
        key = str(value).lower() if isinstance(value, bool) else str(value)
        if spec['family'] == 'int' or base in ('integer_t', 'long_t'):
            if isinstance(value, bool) or not _is_int(value):
                return _issue(path, spec['ocsf'], 'error', 'type', f'{caption} must be one of the listed options.')
            key = str(int(value))
        if key not in spec['enum']:
            allowed = ', '.join(f'{k} ({v["caption"]})' for k, v in list(spec['enum'].items())[:8])
            return _issue(path, spec['ocsf'], 'error', 'enum', f'{caption}: "{value}" is not a valid option. Allowed: {allowed}.')
        return None
    if base in ('integer_t', 'long_t'):
        if isinstance(value, bool) or not _is_int(value):
            return _issue(path, spec['ocsf'], 'error', 'type', f'{caption} must be a whole number.')
        value = int(value)
    elif base == 'float_t':
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            try:
                float(value)
            except (TypeError, ValueError):
                return _issue(path, spec['ocsf'], 'error', 'type', f'{caption} must be a number.')
    elif base == 'boolean_t':
        if not isinstance(value, bool):
            return _issue(path, spec['ocsf'], 'error', 'type', f'{caption} must be true or false.')
    elif base == 'string_t':
        if not isinstance(value, str):
            return _issue(path, spec['ocsf'], 'error', 'type', f'{caption} must be text.')
        if spec.get('max_len') and len(value) > spec['max_len']:
            return _issue(path, spec['ocsf'], 'error', 'max_len',
                          f'{caption} is too long ({len(value)} > {spec["max_len"]} characters).')
        if spec.get('regex') and not _rx(spec['regex']).search(value):
            return _issue(path, spec['ocsf'], 'error', 'format',
                          f'{caption} is not a valid {spec["type"].removesuffix("_t").replace("_", " ")}.')
    if spec.get('range') and base in ('integer_t', 'long_t', 'float_t'):
        lo, hi = spec['range']
        if not lo <= float(value) <= hi:
            return _issue(path, spec['ocsf'], 'error', 'range', f'{caption} must be between {lo} and {hi}.')
    return None


def _is_int(value):
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return value.is_integer()
    if isinstance(value, str):
        return bool(re.fullmatch(r'-?\d+', value.strip()))
    return False


def derive(entity_name: str, data: dict) -> dict:
    """Fill values OCSF defines as derivable (fixed class ids, sibling captions, type_uid)."""
    ent = registry.entity(entity_name)
    if not ent:
        return data
    fields = ent['fields']
    for name, spec in fields.items():
        if spec['kind'] != 'enum' or spec.get('deprecated'):
            continue
        if is_empty(data.get(name)) and len(spec['enum']) == 1 and name in ('class_uid', 'category_uid'):
            only = next(iter(spec['enum']))
            data[name] = int(only) if spec['family'] == 'int' else only
    if ent['kind'] == 'event' and 'type_uid' in fields:
        cls, act = data.get('class_uid'), data.get('activity_id')
        if _is_int(cls) and _is_int(act):
            data['type_uid'] = int(cls) * 100 + int(act)
    for name, spec in fields.items():
        sib = spec.get('sibling')
        if spec['kind'] != 'enum' or not sib or sib not in fields:
            continue
        value = data.get(name)
        if is_empty(value) or str(value) == '99':
            continue
        caption = spec['enum'].get(str(value), {}).get('caption')
        if caption and is_empty(data.get(sib)):
            data[sib] = caption
    return data


def validate(entity_name: str, data: dict, *, path: str = '', check_unknown=True,
             skip_fields=(), _depth=0) -> list[dict]:
    """Validate ``data`` against an entity; nested dicts are validated recursively."""
    ent = registry.entity(entity_name)
    if ent is None:
        return [_issue(path, '', 'error', 'unknown_entity', f'Unknown entity "{entity_name}".')]
    issues: list[dict] = []
    fields = ent['fields']
    prefix = f'{path}.' if path else ''

    if check_unknown:
        for key in data:
            if key not in fields and not key.startswith('_'):
                issues.append(_issue(prefix + key, key, 'error', 'unknown_field',
                                     f'"{key}" is not an attribute of {ent["caption"]} in this schema.'))

    for name, spec in fields.items():
        if name in skip_fields:
            continue
        value = data.get(name)
        fpath = prefix + name
        if is_empty(value):
            if spec.get('deprecated'):
                continue
            if spec['requirement'] == 'required':
                issues.append(_issue(fpath, name, 'error', 'required', f'{spec["caption"]} is required.'))
            elif spec['requirement'] == 'recommended':
                issues.append(_issue(fpath, name, 'warning', 'recommended',
                                     f'{spec["caption"]} is recommended but empty.'))
            continue
        if spec.get('deprecated'):
            issues.append(_issue(fpath, name, 'warning', 'deprecated',
                                 f'{spec["caption"]} is no longer part of the OCSF schema (kept for your data).'))
        kind = spec['kind']
        if kind in ('primitive', 'enum'):
            if isinstance(value, (list, dict)):
                issues.append(_issue(fpath, name, 'error', 'type', f'{spec["caption"]} must be a single value.'))
                continue
            problem = check_scalar(spec, value, fpath)
            if problem:
                issues.append(problem)
            elif kind == 'enum' and str(value) == '99' and spec.get('sibling') in fields \
                    and is_empty(data.get(spec['sibling'])):
                sib = fields[spec['sibling']]
                issues.append(_issue(prefix + sib['ocsf'], sib['ocsf'], 'warning', 'other_needs_label',
                                     f'{spec["caption"]} is "Other": describe it in {sib["caption"]}.'))
        elif kind in ('primitive_array', 'enum_array'):
            if not isinstance(value, list):
                issues.append(_issue(fpath, name, 'error', 'type', f'{spec["caption"]} must be a list.'))
                continue
            for i, item in enumerate(value):
                if isinstance(item, (list, dict)):
                    issues.append(_issue(f'{fpath}[{i}]', name, 'error', 'type', f'{spec["caption"]} items must be single values.'))
                    continue
                problem = check_scalar(spec, item, f'{fpath}[{i}]')
                if problem:
                    issues.append(problem)
        elif kind == 'object':
            issues += _check_link(spec, value, fpath, _depth)
        elif kind == 'object_array':
            if not isinstance(value, list):
                issues.append(_issue(fpath, name, 'error', 'type', f'{spec["caption"]} must be a list.'))
                continue
            for i, item in enumerate(value):
                issues += _check_link(spec, item, f'{fpath}[{i}]', _depth)
        # kind == 'json': any JSON value is acceptable.

    issues += _check_constraints(ent, data, prefix)
    return issues


def _check_link(spec, value, path, depth):
    target = spec.get('object_type') or spec['family'].split(':', 1)[1]
    if isinstance(value, dict):
        if depth > 8:
            return []
        return validate(target, value, path=path, _depth=depth + 1)
    if isinstance(value, bool) or not _is_int(value):
        return [_issue(path, spec['ocsf'], 'error', 'type',
                       f'{spec["caption"]} must link to a saved {target} entry (its id) or be a nested object.')]
    model = registry.model_for(target)
    if model is not None and not model.objects.filter(pk=int(value)).exists():
        return [_issue(path, spec['ocsf'], 'error', 'not_found', f'{spec["caption"]}: entry #{value} does not exist.')]
    return []


def _check_constraints(ent, data, prefix):
    issues = []
    cons = ent.get('constraints') or {}
    fields = ent['fields']
    present = lambda n: n in fields and not is_empty(data.get(n))  # noqa: E731
    for name in ('at_least_one', 'just_one'):
        group = [n for n in cons.get(name, []) if n in fields and not fields[n].get('deprecated')]
        if not group:
            continue
        count = sum(present(n) for n in group)
        captions = ' / '.join(fields[n]['caption'] for n in group)
        if name == 'at_least_one' and count == 0:
            issues.append(_issue(prefix.rstrip('.') or '', '__all__', 'error', 'at_least_one',
                                 f'Fill at least one of: {captions}.'))
        if name == 'just_one' and count != 1:
            issues.append(_issue(prefix.rstrip('.') or '', '__all__', 'error', 'just_one',
                                 f'Fill exactly one of: {captions}.'))
    return issues


def errors(issues):
    return [i for i in issues if i['level'] == 'error']


def warnings(issues):
    return [i for i in issues if i['level'] == 'warning']


def integrity(entity_name: str, data: dict) -> dict:
    """Score used for the integrity bar.

    Counts every required field (the same list the Logs page shows) plus one
    check per "fill at least one / exactly one" group. Required fields that are
    filled in automatically (class ids, type_uid...) count as done, so
    ``required_total - required_done`` equals the number of "required" errors
    a user can actually fix.
    """
    ent = registry.entity(entity_name)
    if not ent:
        return {'required_total': 0, 'required_done': 0, 'auto': 0, 'groups': 0, 'percent': 100}
    req = [f for f in ent['fields'].values() if f['requirement'] == 'required' and not f.get('deprecated')]
    auto = [f for f in req if f['ocsf'] in registry.DERIVED_FIELDS]
    manual = [f for f in req if f['ocsf'] not in registry.DERIVED_FIELDS]
    done = len(auto) + sum(1 for f in manual if not is_empty(data.get(f['ocsf'])))
    groups = 0
    cons = ent.get('constraints') or {}
    for name in ('at_least_one', 'just_one'):
        group = [n for n in cons.get(name, []) if n in ent['fields'] and not ent['fields'][n].get('deprecated')]
        if not group:
            continue
        groups += 1
        filled = sum(1 for n in group if not is_empty(data.get(n)))
        if (name == 'at_least_one' and filled) or (name == 'just_one' and filled == 1):
            done += 1
    total = len(req) + groups
    pct = 100 if not total else round(done * 100 / total)
    return {'required_total': total, 'required_done': done, 'auto': len(auto), 'groups': groups, 'percent': pct}
