"""
Generic create / update / export of OCSF records.

``save_record`` accepts the same shape as an OCSF JSON document: links may be
ids of existing entries *or* nested objects, which are created on the fly.
So pasting a full OCSF Authentication event creates the User, Endpoint,
Metadata... entries it contains, all in one transaction.
"""
from __future__ import annotations

from django.db import transaction
from django.dispatch import Signal

from . import registry, validation

# Sent after a record is created, updated or deleted. Frontends listen to it
# (quest log, achievements) so the backend stays UI-agnostic.
record_changed = Signal()  # kwargs: entity, instance, action, client


class RecordError(Exception):
    def __init__(self, issues):
        super().__init__('Validation failed')
        self.issues = issues


def coerce(spec, value):
    """Turn form/JSON input into the Python value the column stores."""
    if validation.is_empty(value):
        return [] if spec['kind'] == 'object_array' else None
    kind, family = spec['kind'], spec['family']
    if kind in ('primitive', 'enum'):
        if family == 'int' and validation._is_int(value) and not isinstance(value, bool):
            return int(value)
        if family == 'float':
            try:
                return float(value)
            except (TypeError, ValueError):
                return value
        if family == 'bool' and isinstance(value, str):
            return {'true': True, 'false': False, 'on': True, '1': True, '0': False}.get(value.lower(), value)
    if kind in ('primitive_array', 'enum_array') and isinstance(value, list):
        return [coerce({**spec, 'kind': 'primitive'}, v) for v in value if not validation.is_empty(v)]
    return value


def normalise(entity_name: str, data: dict) -> dict:
    ent = registry.entity(entity_name)
    out = {}
    for key, value in data.items():
        spec = ent['fields'].get(key)
        if spec is None:
            out[key] = value
        elif spec['kind'] == 'object' and isinstance(value, dict):
            out[key] = normalise(spec['family'][3:], value)
        elif spec['kind'] == 'object_array' and isinstance(value, list):
            out[key] = [normalise(spec['family'][4:], v) if isinstance(v, dict) else coerce(spec, v) for v in value]
        else:
            out[key] = coerce(spec, value)
    return out


def check(entity_name: str, data: dict, instance=None) -> tuple[dict, list[dict]]:
    """Normalise + derive + validate. Returns (clean data, issues)."""
    data = normalise(entity_name, {k: v for k, v in data.items() if not k.startswith('_')})
    if instance is not None:
        merged = instance.ocsf_values(include_m2m=True)
        merged.update(data)
        data = merged
    data = validation.derive(entity_name, data)
    return data, validation.validate(entity_name, data)


@transaction.atomic
def save_record(entity_name: str, data: dict, instance=None, client=None, _nested=False):
    ent = registry.entity(entity_name)
    model = registry.model_for(entity_name)
    if ent is None or model is None:
        raise RecordError([{'path': '', 'field': '', 'level': 'error', 'code': 'unknown_entity',
                            'message': f'Unknown entity "{entity_name}".'}])
    data, issues = check(entity_name, data, instance)
    if not _nested and validation.errors(issues):
        raise RecordError(issues)

    created = instance is None
    instance = instance or model()
    m2m = {}
    for name, spec in ent['fields'].items():
        if name not in data:
            continue
        value = data[name]
        if spec['kind'] == 'object':
            if isinstance(value, dict):
                value = save_record(spec['family'][3:], value, client=client, _nested=True)[0].pk
            setattr(instance, spec['field'] + '_id', value)
        elif spec['kind'] == 'object_array':
            ids = []
            for item in value or []:
                if isinstance(item, dict):
                    item = save_record(spec['family'][4:], item, client=client, _nested=True)[0].pk
                ids.append(item)
            m2m[spec['field']] = ids
        else:
            setattr(instance, spec['field'], value)
    instance.save()
    for field, ids in m2m.items():
        getattr(instance, field).set(ids)
    record_changed.send(sender=model, entity=entity_name, instance=instance,
                        action='create' if created else 'update',
                        client=(client or {}) if not _nested else {'nested': True},
                        issues=issues)
    return instance, issues


def delete_record(entity_name: str, instance, client=None):
    from django.db.models import ProtectedError
    label, pk = str(instance), instance.pk
    linked = list(find_references(entity_name, pk))
    if linked:
        raise ProtectedError(f'{label} is still linked from {len(linked)} entr{"y" if len(linked) == 1 else "ies"}.',
                             set())
    instance.delete()
    record_changed.send(sender=type(instance), entity=entity_name, instance=instance, action='delete',
                        client=client or {}, issues=[], label=label, pk=pk)


def find_references(entity_name: str, pk):
    """Yield (entity, instance, field caption) for every record linking to this one."""
    for ent in registry.ledger().values():
        model = registry.model_for(ent['name'])
        if model is None:
            continue
        for spec in ent['fields'].values():
            fam = spec['family']
            if fam == f'fk:{entity_name}':
                qs = model.objects.filter(**{spec['field'] + '_id': pk})
            elif fam == f'm2m:{entity_name}':
                qs = model.objects.filter(**{spec['field']: pk})
            else:
                continue
            for obj in qs[:50]:
                yield ent, obj, spec['caption']


def export(instance, depth=6, _seen=None) -> dict:
    """Render a record as an OCSF JSON document (nested, empty values dropped)."""
    _seen = (_seen or set()) | {(type(instance), instance.pk)}
    ent = instance.ocsf_entity()
    out = {}
    for name, spec in ent['fields'].items():
        if spec['kind'] == 'object':
            target = getattr(instance, spec['field'])
            if target is not None:
                out[name] = (export(target, depth - 1, _seen)
                             if depth > 0 and (type(target), target.pk) not in _seen else {'_ref': target.pk})
        elif spec['kind'] == 'object_array':
            if instance.pk:
                items = list(getattr(instance, spec['field']).all())
                if items:
                    out[name] = [export(t, depth - 1, _seen) if depth > 0 and (type(t), t.pk) not in _seen
                                 else {'_ref': t.pk} for t in items]
        else:
            value = getattr(instance, spec['field'])
            if not validation.is_empty(value):
                out[name] = value
    return out
