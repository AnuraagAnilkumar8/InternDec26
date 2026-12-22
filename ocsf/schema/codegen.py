"""
Turns ``resolved_schema.json`` into Django models.

Two outputs:

* ``ocsf/generated/entities.json`` -- the *ledger*: every entity and field the
  app has ever generated, with full metadata. The runtime registry, the admin,
  validation and the API all read this file.
* ``ocsf/models.py`` -- plain Django models rendered from the ledger.

Data safety rules (the ledger is what makes them possible):

* A field or entity that disappears from the schema is **kept** and flagged
  ``deprecated`` -- its column/table stays, so no data is lost.
* A field whose storage *family* changes (e.g. text -> integer, or a link to a
  different component) keeps its old storage and gets a ``schema_conflict``
  note instead of being silently altered.
* Output is deterministic (sorted everywhere, no timestamps), so regenerating
  from an unchanged schema yields byte-identical files and no new migration.

Storage choices are deliberately coarse (all text is TextField, all integers
BigIntegerField, every column nullable). Requirement levels, regexes, max
lengths and ranges are enforced by ``ocsf.validation`` -- not by the database --
so tightening a rule in a new OCSF release never needs a risky migration.
"""
from __future__ import annotations

import json
import keyword
from pathlib import Path

RESERVED = {
    'id', 'pk', 'objects', 'save', 'delete', 'clean', 'check', 'full_clean',
    'validate_unique', 'refresh_from_db', 'serializable_value', 'clean_fields',
    'get_deferred_fields', 'prepare_database_save', 'unique_error_message',
    'date_error_message', 'validate_constraints', 'Meta', 'DoesNotExist',
    'MultipleObjectsReturned',
}

STRING_TYPES = {'string_t'}


def camel(name: str) -> str:
    return ''.join(part.capitalize() for part in name.strip('_').split('_'))


def field_name(attr: str) -> str:
    if keyword.iskeyword(attr) or attr in RESERVED or attr.startswith('ocsf_') or attr.endswith('_'):
        return f'{attr.rstrip("_")}_attr'
    return attr


def classify(attr: dict) -> tuple[str, str]:
    """Return (kind, storage family) for one resolved attribute."""
    base = attr.get('base_type')
    if attr.get('object_type'):
        if attr['is_array']:
            return 'object_array', f'm2m:{attr["object_type"]}'
        return 'object', f'fk:{attr["object_type"]}'
    if base == 'json_t':
        return 'json', 'json'
    if attr['is_array']:
        return ('enum_array' if attr.get('enum') else 'primitive_array'), 'json'
    family = {'integer_t': 'int', 'long_t': 'int', 'float_t': 'float',
              'boolean_t': 'bool'}.get(base, 'str')
    return ('enum' if attr.get('enum') else 'primitive'), family


def build_entities(resolved: dict) -> dict:
    """Ledger-shaped description of every entity in a resolved schema."""
    entities = {}
    taken_models = set()
    # Objects first so that event classes get the suffix on a name clash.
    ordered = [('object', n, o) for n, o in resolved['objects'].items()] + \
              [('event', n, e) for n, e in resolved['events'].items()]
    for kind, name, ent in ordered:
        model = camel(name)
        if model in taken_models or model in ('OcsfObject', 'OcsfEvent'):
            model += 'Event' if kind == 'event' else 'Object'
        taken_models.add(model)
        fields = {}
        for attr_name, attr in ent['attributes'].items():
            fkind, family = classify(attr)
            spec = {
                'ocsf': attr_name,
                'field': field_name(attr_name),
                'kind': fkind,
                'family': family,
                'caption': attr['caption'],
                'description': attr['description'],
                'requirement': attr['requirement'],
                'group': attr.get('group', ''),
                'type': attr['type'],
                'base_type': attr.get('base_type'),
                'is_array': attr['is_array'],
            }
            for key in ('enum', 'sibling', 'profile', 'regex', 'max_len', 'range',
                        'object_type', 'out_of_scope_object', 'observable'):
                if key in attr:
                    spec[key] = attr[key]
            fields[attr_name] = spec
        entry = {
            'name': name,
            'kind': kind,
            'model': model,
            'table': f'ocsf_{name}',
            'caption': ent['caption'],
            'description': ent['description'],
            'constraints': ent.get('constraints', {}),
            'lineage': ent.get('lineage', []),
            'source': ent.get('source', ''),
            'deprecated': False,
            'fields': fields,
        }
        if kind == 'event':
            entry.update({k: ent[k] for k in ('uid', 'class_uid', 'category', 'category_uid')})
        else:
            entry['depth'] = ent.get('depth')
        entities[name] = entry
    return entities


def merge_ledger(previous: dict, current: dict, can_promote=None) -> tuple[dict, list[str]]:
    """Fold the freshly built entities into the previous ledger without losing anything.

    ``can_promote(entity, old_field_spec)`` may return True to let a field that
    was stored as JSON only because its object was out of scope become a real
    link now that the object is generated. The caller must only say yes when
    that column holds no data, so nothing can be lost.
    """
    notes: list[str] = []
    merged = {}
    for name in sorted(set(previous) | set(current)):
        old, new = previous.get(name), current.get(name)
        if new is None:
            ent = json.loads(json.dumps(old))
            if not ent.get('deprecated'):
                notes.append(f'Entity "{name}" left the schema: kept as deprecated (table {ent["table"]} untouched).')
            ent['deprecated'] = True
            for f in ent['fields'].values():
                f['deprecated'] = True
            merged[name] = ent
            continue
        ent = json.loads(json.dumps(new))
        if old:
            # Keep the model/table names the database already uses.
            ent['model'], ent['table'] = old['model'], old['table']
            for fname, ofield in old['fields'].items():
                nfield = ent['fields'].get(fname)
                if nfield is None:
                    kept = json.loads(json.dumps(ofield))
                    if not kept.get('deprecated'):
                        notes.append(f'Field "{name}.{fname}" left the schema: kept as deprecated.')
                    kept['deprecated'] = True
                    kept['requirement'] = 'optional'
                    ent['fields'][fname] = kept
                elif (nfield['family'] != ofield['family'] and ofield['family'] == 'json'
                      and ofield.get('out_of_scope_object') == nfield.get('object_type')
                      and not ofield.get('deprecated') and can_promote and can_promote(name, ofield)):
                    notes.append(f'Field "{name}.{fname}" is now a real link ({nfield["family"]}); '
                                 'it was an empty JSON placeholder, so no data is affected.')
                    nfield['field'] = ofield['field']
                elif nfield['family'] != ofield['family']:
                    kept = json.loads(json.dumps(ofield))
                    kept['schema_conflict'] = (f'Schema now defines this as {nfield["family"]} '
                                               f'(stored as {ofield["family"]}); storage kept to protect data.')
                    kept['requirement'] = nfield['requirement']
                    notes.append(f'Field "{name}.{fname}" changed type {ofield["family"]} -> '
                                 f'{nfield["family"]}: old storage kept, flagged schema_conflict.')
                    ent['fields'][fname] = kept
                else:
                    nfield['field'] = ofield['field']
        ent['fields'] = dict(sorted(ent['fields'].items()))
        merged[name] = ent
    # A kept field may point at an entity that is no longer generated: keep those too.
    return merged, notes


# --------------------------------------------------------------------------
# models.py rendering
# --------------------------------------------------------------------------
def _choices(spec):
    if not spec.get('enum'):
        return None
    numeric = spec['family'] == 'int'
    return [((int(k) if numeric else k), v['caption']) for k, v in spec['enum'].items()]


def _field_line(ent: dict, spec: dict, models_by_entity: dict) -> str:
    verbose = repr(spec['caption'])
    kind = spec['kind']
    family = spec['family']
    if family.startswith('fk:'):
        target = models_by_entity[family[3:]]
        return (f"models.ForeignKey({target!r}, models.PROTECT, null=True, blank=True, "
                f"related_name='+', verbose_name={verbose})")
    if family.startswith('m2m:'):
        target_entity = family[4:]
        target = models_by_entity[target_entity]
        extra = ', symmetrical=False' if target_entity == ent['name'] else ''
        return (f"models.ManyToManyField({target!r}, blank=True, related_name='+', "
                f"db_table={ent['table'] + '__' + spec['ocsf']!r}, verbose_name={verbose}{extra})")
    if family == 'json':
        return f'models.JSONField({verbose}, null=True, blank=True)'
    cls = {'int': 'BigIntegerField', 'float': 'FloatField', 'bool': 'BooleanField',
           'str': 'TextField'}[family]
    args = [verbose, 'null=True', 'blank=True']
    if kind == 'enum':
        args.append(f'choices={_choices(spec)!r}')
    if spec['field'] != spec['ocsf']:
        args.append(f"db_column={spec['ocsf']!r}")
    return f'models.{cls}({", ".join(args)})'


def render_models(ledger: dict, version: str) -> str:
    models_by_entity = {name: ent['model'] for name, ent in ledger.items()}
    out = [
        '# ---------------------------------------------------------------------------',
        f'# AUTO-GENERATED by `manage.py generate_ocsf` from OCSF {version}.',
        '# Do not edit by hand: change the schema or the generator and regenerate.',
        '# ---------------------------------------------------------------------------',
        'from django.db import models',
        '',
        'from ocsf.base import OcsfEvent, OcsfObject',
    ]
    for name, ent in sorted(ledger.items(), key=lambda kv: kv[1]['model']):
        base = 'OcsfEvent' if ent['kind'] == 'event' else 'OcsfObject'
        out += ['', '', f'class {ent["model"]}({base}):']
        doc = ent['caption'] + (' (deprecated: no longer in the OCSF schema)' if ent.get('deprecated') else '')
        out.append(f'    """{doc}"""')
        out.append('')
        out.append(f'    ocsf_name = {name!r}')
        for spec in ent['fields'].values():
            out.append(f'    {spec["field"]} = {_field_line(ent, spec, models_by_entity)}')
        out += [
            '',
            '    class Meta:',
            f'        db_table = {ent["table"]!r}',
            f'        verbose_name = {ent["caption"]!r}',
            f'        verbose_name_plural = {ent["caption"]!r}',
        ]
    return '\n'.join(out) + '\n'


def write_if_changed(path: Path, text: str) -> bool:
    if path.exists() and path.read_text(encoding='utf-8') == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')
    return True


def dump_json(data) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + '\n'
