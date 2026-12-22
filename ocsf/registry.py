"""
Runtime view of the generated schema.

Everything that needs to know "which entities exist and what fields they
have" (admin, validation, API, frontend) goes through this module, which
reads ``ocsf/generated/entities.json`` written by ``generate_ocsf``.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from django.apps import apps
from django.conf import settings

GENERATED_DIR = Path(__file__).resolve().parent / 'generated'
LEDGER_PATH = GENERATED_DIR / 'entities.json'
INFO_PATH = GENERATED_DIR / 'info.json'

REQ_ORDER = {'required': 0, 'recommended': 1, 'optional': 2}
# Fields OCSF derives automatically for event classes; shown but pre-filled.
DERIVED_FIELDS = {'class_uid', 'category_uid', 'type_uid', 'class_name', 'category_name',
                  'activity_name', 'type_name', 'severity', 'status', 'disposition'}


@lru_cache(maxsize=1)
def ledger() -> dict:
    if not LEDGER_PATH.exists():
        return {}
    return json.loads(LEDGER_PATH.read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def info() -> dict:
    if not INFO_PATH.exists():
        return {'ocsf_version': getattr(settings, 'OCSF_VERSION', '?'), 'categories': {}}
    return json.loads(INFO_PATH.read_text(encoding='utf-8'))


def reload():
    ledger.cache_clear()
    info.cache_clear()


def entity(name: str) -> dict | None:
    return ledger().get(name)


def entities(kind: str | None = None, include_deprecated=False):
    out = [e for e in ledger().values()
           if (kind is None or e['kind'] == kind) and (include_deprecated or not e.get('deprecated'))]
    return sorted(out, key=lambda e: e['caption'].lower())


def model_for(name: str):
    ent = entity(name)
    if not ent:
        return None
    try:
        return apps.get_model('ocsf', ent['model'])
    except LookupError:
        return None


def entity_for_model(model) -> dict | None:
    return entity(getattr(model, 'ocsf_name', ''))


def ordered_fields(ent: dict):
    """Fields in the order a person should meet them: required -> recommended -> optional."""
    return sorted(ent['fields'].values(),
                  key=lambda f: (bool(f.get('deprecated')), REQ_ORDER.get(f['requirement'], 3), f['ocsf']))


# Attributes that make a good human label for a record, in preference order.
LABEL_KEYS = ('name', 'title', 'hostname', 'full_name', 'email_addr', 'uid', 'ip', 'path',
              'url_string', 'value', 'key', 'version', 'type', 'caption', 'label', 'domain')


def record_label(instance) -> str:
    ent = entity_for_model(type(instance))
    if not ent:
        return str(instance.pk)
    fields = ent['fields']
    if ent['kind'] == 'event':
        parts = []
        act = fields.get('activity_id')
        if act and getattr(instance, act['field'], None) is not None:
            val = str(getattr(instance, act['field']))
            parts.append(act.get('enum', {}).get(val, {}).get('caption', val))
        msg = fields.get('message')
        if msg and getattr(instance, msg['field'], None):
            parts.append(str(getattr(instance, msg['field']))[:60])
        if parts:
            return ': '.join(parts)
        return f'{ent["caption"]} #{instance.pk}'
    for key in LABEL_KEYS:
        spec = fields.get(key)
        if spec and spec['kind'] in ('primitive', 'enum'):
            val = getattr(instance, spec['field'], None)
            if val not in (None, ''):
                if spec['kind'] == 'enum':
                    val = spec['enum'].get(str(val), {}).get('caption', val)
                return str(val)[:80]
    return f'{ent["caption"]} #{instance.pk}'
