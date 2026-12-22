"""
python manage.py check_schema [--schema PATH] [--only-problems] [--name user,device]

A read-only "second opinion" on what generate_ocsf built.

It reads the official OCSF files again with its OWN small reader (it does not
import the generator's loader, so a mistake in one is not silently copied by
the other), works out what every Log and Component should look like, and
compares that with three things:

  1. the generated field list   (ocsf/generated/entities.json)
  2. the Django models          (ocsf/models.py)
  3. the real database tables   (db.sqlite3, i.e. migrations were applied)

For each entity it checks: same field names, same importance (required /
recommended / optional), same allowed values for enum fields, links point to
the right Component, the storage type fits, and the table and columns exist.

Nothing is written anywhere. Exit code is 1 if anything FAILS.
"""
import copy
import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, models

from ocsf import registry

ABSTRACT_OBJECTS = {'object'}
PRIMITIVES = {'boolean_t', 'float_t', 'integer_t', 'json_t', 'long_t', 'string_t'}
# OCSF works these out from the class itself, so their allowed values are computed.
DERIVED_ENUMS = {'category_uid', 'class_uid', 'type_uid'}


def _load(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


class OfficialSchema:
    """A deliberately separate, minimal reader of the raw OCSF folder."""

    def __init__(self, root, profiles):
        self.root = Path(root)
        self.profiles = set(profiles)
        self.version = _load(self.root / 'version.json')['version']
        dictionary = _load(self.root / 'dictionary.json')
        self.dictionary = dictionary['attributes']
        self.types = dictionary['types']['attributes']
        self.categories = _load(self.root / 'categories.json')['attributes']
        self.events = self._files('events')
        self.objects = self._files('objects')

    def _files(self, folder):
        found = {}
        for path in sorted((self.root / folder).rglob('*.json')):
            data = _load(path)
            if data.get('name'):
                data['_file'] = path.relative_to(self.root).as_posix()
                found[data['name']] = data
        return found

    # -- what should exist ------------------------------------------------
    def expected_events(self):
        return sorted(n for n, d in self.events.items() if 'uid' in d and not n.startswith('_'))

    def expected_objects(self):
        return sorted(n for n in self.objects if not n.startswith('_') and n not in ABSTRACT_OBJECTS)

    # -- reading one entity -----------------------------------------------
    @staticmethod
    def _overlay(under, over):
        """Put one attribute definition on top of another (enums combine)."""
        result = copy.deepcopy(under)
        for key, value in over.items():
            if key == 'enum' and isinstance(value, dict) and isinstance(result.get('enum'), dict):
                combined = dict(result['enum'])
                for k, v in value.items():
                    combined[k] = {**combined.get(k, {}), **v}
                result['enum'] = combined
            else:
                result[key] = copy.deepcopy(value)
        return result

    def _overlay_all(self, under, over):
        result = {k: copy.deepcopy(v) for k, v in under.items()}
        for name, spec in over.items():
            result[name] = self._overlay(result[name], spec) if name in result else copy.deepcopy(spec)
        return result

    def _own_attributes(self, block):
        block = dict(block or {})
        includes = block.pop('$include', [])
        if isinstance(includes, str):
            includes = [includes]
        pulled = {}
        for rel in includes:
            inc = _load(self.root / rel)
            from_profile = inc.get('meta') == 'profile' or rel.startswith('profiles/')
            notes = inc.get('annotations', {})
            for name, spec in self._own_attributes(inc.get('attributes', {})).items():
                spec = {**notes, **spec}
                if from_profile and 'profile' not in spec:
                    spec['profile'] = inc.get('name')
                pulled[name] = self._overlay(pulled[name], spec) if name in pulled else spec
        return self._overlay_all(pulled, block)

    def _chain(self, name, index, seen=()):
        raw = index[name]
        own = self._own_attributes(raw.get('attributes', {}))
        parent = raw.get('extends')
        if parent and parent != name and parent in index and parent not in seen:
            inherited, parent_raw = self._chain(parent, index, seen + (name,))
            raw = {**{k: parent_raw[k] for k in ('category',) if k in parent_raw}, **raw}
            return self._overlay_all(inherited, own), raw
        return own, raw

    def _primitive(self, type_name):
        seen = set()
        while type_name in self.types and type_name not in PRIMITIVES and type_name not in seen:
            seen.add(type_name)
            type_name = self.types[type_name].get('type') or type_name
        return type_name

    def describe(self, name, kind):
        """{field: {requirement, enum keys, link target, storage}} as OCSF defines it."""
        index = self.events if kind == 'event' else self.objects
        attrs, raw = self._chain(name, index)
        fields, skipped = {}, []
        for fname, spec in attrs.items():
            if not isinstance(spec, dict):
                skipped.append(f'{fname} (not a definition)')
                continue
            if spec.get('profile') and spec['profile'] not in self.profiles:
                skipped.append(f'{fname} (profile "{spec["profile"]}" is switched off)')
                continue
            if fname not in self.dictionary:
                fields[fname] = {'problem': 'not in dictionary.json'}
                continue
            full = self._overlay(self.dictionary[fname], spec)
            if '@deprecated' in full:
                skipped.append(f'{fname} (deprecated by OCSF)')
                continue
            type_name = full.get('type', 'string_t')
            is_array = bool(full.get('is_array'))
            req = full.get('requirement', 'optional')
            if req not in ('required', 'recommended', 'optional'):
                req = 'optional'
            target = type_name if (type_name in self.objects and type_name not in ABSTRACT_OBJECTS
                                   and type_name not in self.types) else None
            if target:
                storage = f'm2m:{target}' if is_array else f'fk:{target}'
            elif is_array or self._primitive(type_name) == 'json_t' or type_name == 'object':
                storage = 'json'
            else:
                storage = {'integer_t': 'int', 'long_t': 'int', 'float_t': 'float',
                           'boolean_t': 'bool'}.get(self._primitive(type_name), 'str')
            enum = full.get('enum') if isinstance(full.get('enum'), dict) else None
            fields[fname] = {
                'requirement': req,
                'enum': set(map(str, enum)) if enum else None,
                'storage': storage,
            }
        if kind == 'event':
            self._derive_class_values(raw, fields)
        return fields, skipped, raw['_file']

    def _derive_class_values(self, raw, fields):
        cat_uid = self.categories[raw['category']]['uid']
        class_uid = cat_uid * 1000 + raw['uid']
        if 'category_uid' in fields:
            fields['category_uid']['enum'] = {str(cat_uid)}
        if 'class_uid' in fields:
            fields['class_uid']['enum'] = {str(class_uid)}
        if 'type_uid' in fields and fields.get('activity_id', {}).get('enum'):
            fields['type_uid']['enum'] = {str(class_uid * 100 + int(k)) for k in fields['activity_id']['enum']}


MODEL_FIELD_FOR = {
    'int': models.BigIntegerField, 'float': models.FloatField, 'bool': models.BooleanField,
    'str': models.TextField, 'json': models.JSONField,
}


class Command(BaseCommand):
    help = 'Compare what the app built against the official OCSF schema files (read-only).'

    def add_arguments(self, parser):
        parser.add_argument('--schema', default=str(settings.OCSF_SCHEMA_DIR),
                            help='OCSF schema folder (default: settings.OCSF_SCHEMA_DIR).')
        parser.add_argument('--only-problems', action='store_true',
                            help='Hide the PASS lines; show only WARN and FAIL.')
        parser.add_argument('--name', default='',
                            help='Check only these, comma separated, e.g. user,device,authentication.')

    def handle(self, *args, **opts):
        root = Path(opts['schema'])
        if not (root / 'dictionary.json').exists():
            raise CommandError(f'{root} is not an OCSF schema folder (dictionary.json missing).')
        official = OfficialSchema(root, getattr(settings, 'OCSF_PROFILES', ['host']))
        ledger = registry.ledger()
        wanted = {n.strip() for n in opts['name'].split(',') if n.strip()}
        self.only_problems = opts['only_problems']
        tables = set(connection.introspection.table_names())

        self.stdout.write(self.style.MIGRATE_HEADING('OCSF schema check (read-only)'))
        self.stdout.write(f'  Official files : {root}')
        self.stdout.write(f'  Profiles on    : {", ".join(sorted(official.profiles)) or "none"}')
        self.counts = {'PASS': 0, 'WARN': 0, 'FAIL': 0}

        # -- version ----------------------------------------------------
        app_version = registry.info().get('ocsf_version')
        versions = {official.version, settings.OCSF_VERSION, app_version}
        self._line('FAIL' if len(versions) > 1 else 'PASS', 'OCSF version',
                   f'files {official.version}, settings {settings.OCSF_VERSION}, app {app_version}')

        # -- every Log and Component exists ----------------------------
        for kind, expected, label in (('event', official.expected_events(), 'Logs (event classes)'),
                                      ('object', official.expected_objects(), 'Components (objects)')):
            built = {n for n, e in ledger.items() if e['kind'] == kind and not e.get('deprecated')}
            missing = sorted(set(expected) - built)
            extra = sorted(built - set(expected))
            detail = f'{len(expected)} in the official files, {len(built)} in the app'
            if missing:
                detail += f'; missing: {", ".join(missing)}'
            if extra:
                detail += f'; not in the files: {", ".join(extra)}'
            self._line('FAIL' if missing or extra else 'PASS', label, detail)

        self.stdout.write('')
        # -- each entity, field by field --------------------------------
        for kind, names in (('event', official.expected_events()), ('object', official.expected_objects())):
            self.stdout.write(self.style.MIGRATE_HEADING('Logs' if kind == 'event' else 'Components'))
            for name in names:
                if wanted and name not in wanted:
                    continue
                self._check_entity(official, ledger, tables, kind, name)
            self.stdout.write('')

        c = self.counts
        summary = f'{c["PASS"]} passed, {c["WARN"]} warnings, {c["FAIL"]} failed'
        style = self.style.ERROR if c['FAIL'] else (self.style.WARNING if c['WARN'] else self.style.SUCCESS)
        self.stdout.write(style(f'Result: {summary}'))
        if c['FAIL']:
            raise CommandError('The app does not match the official OCSF schema (see FAIL lines above).')

    # ------------------------------------------------------------------
    def _line(self, status, title, detail='', problems=()):
        self.counts[status] += 1
        if status == 'PASS' and self.only_problems:
            return
        style = {'PASS': self.style.SUCCESS, 'WARN': self.style.WARNING, 'FAIL': self.style.ERROR}[status]
        self.stdout.write(f'  {style(status.ljust(4))}  {title.ljust(34, ".")} {detail}')
        for p in problems:
            self.stdout.write(f'          - {p}')

    def _check_entity(self, official, ledger, tables, kind, name):
        try:
            should, skipped, source = official.describe(name, kind)
        except Exception as exc:  # broken file etc.
            self._line('FAIL', name, f'could not read the official file: {exc}')
            return
        ent = ledger.get(name)
        if not ent:
            self._line('FAIL', name, f'{source} has no matching entity in the app')
            return
        problems, warnings = [], []
        built = {f: s for f, s in ent['fields'].items() if not s.get('deprecated')}
        for f, s in ent['fields'].items():
            if s.get('deprecated'):
                warnings.append(f'{f}: no longer in OCSF, kept (marked deprecated) so no data is lost')

        for f in sorted(set(should) - set(built)):
            problems.append(f'{f}: in {source} but missing from the app')
        for f in sorted(set(built) - set(should)):
            problems.append(f'{f}: in the app but not in {source}')

        model = registry.model_for(name)
        if model is None:
            problems.append(f'no Django model ({ent.get("model")}) found')
        elif model._meta.db_table not in tables:
            problems.append(f'database table {model._meta.db_table} does not exist (migrations not applied?)')
            model = None
        columns = set()
        if model is not None:
            with connection.cursor() as cur:
                columns = {c.name for c in connection.introspection.get_table_description(cur, model._meta.db_table)}

        for f in sorted(set(should) & set(built)):
            want, have = should[f], built[f]
            if 'problem' in want:
                problems.append(f'{f}: {want["problem"]}')
                continue
            if want['requirement'] != have['requirement']:
                problems.append(f'{f}: OCSF says {want["requirement"]}, app says {have["requirement"]}')
            have_enum = set(have['enum']) if have.get('enum') else None
            if want['enum'] != have_enum:
                problems.append(f'{f}: allowed values differ (OCSF {sorted(want["enum"] or [])}, '
                                f'app {sorted(have_enum or [])})')
            if want['storage'] != have['family']:
                if have.get('schema_conflict'):
                    warnings.append(f'{f}: OCSF now says {want["storage"]}, old storage '
                                    f'{have["family"]} kept on purpose to protect data')
                else:
                    problems.append(f'{f}: should be stored as {want["storage"]}, app uses {have["family"]}')
            if model is not None:
                problems.extend(self._check_model_field(model, have, tables, columns))

        n = len(should)
        detail = f'{n} fields  ({source})'
        if skipped:
            detail += f'  [{len(skipped)} left out on purpose]'
        status = 'FAIL' if problems else ('WARN' if warnings else 'PASS')
        caption = f'{ent["caption"]} ({name})' if ent['caption'].lower().replace(' ', '_') != name else name
        self._line(status, caption, detail, problems + warnings + (skipped if status != 'PASS' else []))

    def _check_model_field(self, model, spec, tables, columns):
        out = []
        try:
            field = model._meta.get_field(spec['field'])
        except Exception:
            return [f'{spec["ocsf"]}: no such field on the Django model']
        family = spec['family']
        if family.startswith(('fk:', 'm2m:')):
            target_name = family.split(':', 1)[1]
            target = registry.model_for(target_name)
            want_cls = models.ForeignKey if family.startswith('fk:') else models.ManyToManyField
            if not isinstance(field, want_cls):
                out.append(f'{spec["ocsf"]}: model field is {type(field).__name__}, expected {want_cls.__name__}')
            elif field.related_model is not target:
                out.append(f'{spec["ocsf"]}: links to {field.related_model.__name__}, expected {target_name}')
            if isinstance(field, models.ManyToManyField):
                if field.remote_field.through._meta.db_table not in tables:
                    out.append(f'{spec["ocsf"]}: link table {field.remote_field.through._meta.db_table} missing')
            elif field.column not in columns:
                out.append(f'{spec["ocsf"]}: column {field.column} missing from the database')
            return out
        want_cls = MODEL_FIELD_FOR.get(family)
        if want_cls and not isinstance(field, want_cls):
            out.append(f'{spec["ocsf"]}: model field is {type(field).__name__}, expected {want_cls.__name__}')
        if field.column not in columns:
            out.append(f'{spec["ocsf"]}: column {field.column} missing from the database')
        if spec['kind'] == 'enum':
            model_values = {str(v) for v, _ in (field.choices or [])}
            if model_values != set(spec.get('enum') or {}):
                out.append(f'{spec["ocsf"]}: dropdown choices in the model differ from OCSF')
        return out
