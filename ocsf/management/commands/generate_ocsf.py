"""
python manage.py generate_ocsf [--schema PATH] [--classes a,b|all] [--all-objects] [--depth N] [--migrate]

1. Loads dictionary.json, categories.json, events/ and objects/ from the schema.
2. Resolves extends / $include / overrides and collects referenced objects.
3. Writes ocsf/resolved_schema.json.
4. Merges into the ledger (ocsf/generated/entities.json) and renders ocsf/models.py.
5. With --migrate, runs makemigrations + migrate in a fresh process.
"""
import argparse
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ocsf import registry
from ocsf.schema import codegen
from ocsf.schema.loader import SchemaError, SchemaLoader

APP_DIR = Path(__file__).resolve().parents[2]

# How each kind of finding is reported: (group, plain-language title).
FINDING_TITLES = {
    'profile_off': ('Left out', 'Fields from OCSF profiles that are switched off'),
    'deprecated_attribute': ('Left out', 'Fields OCSF has deprecated'),
    'not_a_definition': ('Left out', 'Attribute entries that are not definitions'),
    'file_without_name': ('Left out', 'Schema files with no "name"'),
    'generic_object': ('Simplified', 'Fields of the generic type "object", stored as free JSON'),
    'free_json': ('Simplified', 'Free-form JSON fields (e.g. "unmapped"), contents not checked'),
    'unknown_type': ('Simplified', 'Fields with an unknown type, stored as free JSON'),
    'out_of_scope_link': ('Simplified', 'Links to objects outside the depth limit, stored as JSON'),
    'bad_requirement': ('Simplified', 'Unknown requirement levels, treated as optional'),
    'deprecated_entity': ('Note', 'Logs/Components OCSF has deprecated (still generated)'),
    'ignored_key': ('Not used', 'Schema keys read but not acted on'),
    'unsupported_constraint': ('Not used', 'Constraints other than at_least_one / just_one'),
    'extensions_not_loaded': ('Not used', 'OCSF extensions'),
    'profiles_available_off': ('Not used', 'OCSF profiles available but switched off'),
}
GROUP_ORDER = ('Left out', 'Simplified', 'Not used', 'Note')


def _report_markdown(findings, version, profiles):
    lines = [f'# OCSF {version}: unsupported, simplified and ignored schema parts', '',
             'Written by `python manage.py generate_ocsf`. Do not edit by hand.', '',
             f'Profiles switched on: {", ".join(profiles) or "none"}.', '']
    by_code = {}
    for f in findings:
        by_code.setdefault(f['code'], []).append(f)
    for group in GROUP_ORDER:
        codes = [c for c in by_code if FINDING_TITLES.get(c, ('Note',))[0] == group]
        if not codes:
            continue
        lines += [f'## {group}', '']
        for code in codes:
            items = by_code[code]
            lines += [f'### {FINDING_TITLES.get(code, ("", code))[1]} ({len(items)})', '']
            if code == 'profile_off':
                # One line per profile: which fields it would add, and to how many entities.
                per = {}
                for f in items:
                    per.setdefault(f['detail'], []).append(f)
                for prof, fs in sorted(per.items(), key=lambda kv: -len(kv[1])):
                    attrs = sorted({f['attribute'] for f in fs})
                    ents = {f['entity'] for f in fs}
                    lines.append(f'- **{prof}**: {len(fs)} fields across {len(ents)} entities. '
                                 f'Fields: {", ".join("`" + a + "`" for a in attrs)}')
            elif all(f['entity'] and f['attribute'] for f in items):
                # One line per attribute name, listing the entities that have it.
                per = {}
                for f in items:
                    per.setdefault(f['attribute'], []).append(f)
                for attr, fs in sorted(per.items()):
                    ents = sorted(f['entity'] for f in fs)
                    lines.append(f'- `{attr}` in {len(ents)} {"entity" if len(ents) == 1 else "entities"} '
                                 f'({fs[0]["detail"]}): {", ".join(ents)}')
            else:
                for f in items:
                    where = '.'.join(p for p in (f['entity'], f['attribute']) if p)
                    lines.append(f'- {"`" + where + "`: " if where else ""}{f["detail"]}')
            lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def _column_is_empty(entity: str, spec: dict) -> bool:
    """True only when the stored column holds no value in any row (or has no table yet)."""
    model = registry.model_for(entity)
    if model is None:
        return True
    try:
        return not model.objects.filter(**{spec['field'] + '__isnull': False}).exists()
    except Exception:  # table missing or unreadable: be safe and keep the old storage
        return False


class Command(BaseCommand):
    help = 'Generate Django models from the official OCSF schema.'

    def add_arguments(self, parser):
        parser.add_argument('--schema', default=str(settings.OCSF_SCHEMA_DIR),
                            help='Path to the OCSF schema folder (read-only).')
        default_classes = settings.OCSF_EVENT_CLASSES
        if not isinstance(default_classes, str):
            default_classes = ','.join(default_classes)
        parser.add_argument('--classes', default=default_classes,
                            help='Comma-separated event class names to include, or "all".')
        parser.add_argument('--all-objects', action=argparse.BooleanOptionalAction,
                            default=getattr(settings, 'OCSF_ALL_OBJECTS', False),
                            help='Also generate objects that no selected class references.')
        parser.add_argument('--depth', type=int, default=settings.OCSF_OBJECT_DEPTH,
                            help='How many levels of referenced objects to follow.')
        parser.add_argument('--profiles', default=','.join(settings.OCSF_PROFILES),
                            help='Comma-separated OCSF profiles to apply.')
        parser.add_argument('--allow-version-change', action='store_true',
                            help='Accept a schema whose version differs from settings.OCSF_VERSION.')
        parser.add_argument('--migrate', action='store_true',
                            help='Also run makemigrations and migrate afterwards.')
        parser.add_argument('--show-skipped', action='store_true',
                            help='Print every skipped / simplified schema part, not just the summary.')

    def handle(self, *args, **opts):
        profiles = [p.strip() for p in opts['profiles'].split(',') if p.strip()]
        try:
            loader = SchemaLoader(opts['schema'], profiles=profiles)
            self.stdout.write(f'Reading OCSF schema {loader.version} from {opts["schema"]}')
            if loader.version != settings.OCSF_VERSION and not opts['allow_version_change']:
                raise CommandError(
                    f'Schema is OCSF {loader.version} but this app is pinned to {settings.OCSF_VERSION}. '
                    'Update OCSF_VERSION in settings (or pass --allow-version-change) to upgrade.')
            if opts['classes'].strip().lower() == 'all':
                classes = loader.concrete_events()
            else:
                classes = [c.strip() for c in opts['classes'].split(',') if c.strip()]
            resolved = loader.resolve(classes, depth=opts['depth'], all_objects=opts['all_objects'])
        except SchemaError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(f'  {len(resolved["events"])} event classes, {len(resolved["objects"])} objects '
                          f'(depth {opts["depth"]}, all objects: {"yes" if opts["all_objects"] else "no"}, '
                          f'profiles: {", ".join(profiles) or "none"})')

        findings = loader.report()
        self._print_findings(findings, opts['show_skipped'])

        changed = []
        if codegen.write_if_changed(Path(settings.OCSF_RESOLVED_SCHEMA), codegen.dump_json(resolved)):
            changed.append('resolved_schema.json')
        gen = APP_DIR / 'generated'
        if codegen.write_if_changed(gen / 'schema_report.json', codegen.dump_json(findings)):
            changed.append('generated/schema_report.json')
        if codegen.write_if_changed(gen / 'schema_report.md',
                                    _report_markdown(findings, resolved['ocsf_version'], resolved['profiles'])):
            changed.append('generated/schema_report.md')

        previous = registry.ledger()
        current = codegen.build_entities(resolved)
        ledger, notes = codegen.merge_ledger(previous, current, can_promote=_column_is_empty)
        for note in notes:
            self.stdout.write(self.style.WARNING('  ! ' + note))

        info = {
            'ocsf_version': resolved['ocsf_version'],
            'classes': resolved['classes'],
            'depth': resolved['depth'],
            'all_objects': resolved['all_objects'],
            'profiles': resolved['profiles'],
            'categories': resolved['categories'],
        }
        if codegen.write_if_changed(gen / 'entities.json', codegen.dump_json(ledger)):
            changed.append('generated/entities.json')
        if codegen.write_if_changed(gen / 'info.json', codegen.dump_json(info)):
            changed.append('generated/info.json')
        if codegen.write_if_changed(APP_DIR / 'models.py', codegen.render_models(ledger, resolved['ocsf_version'])):
            changed.append('models.py')
        registry.reload()

        field_total = sum(len(e['fields']) for e in ledger.values())
        self.stdout.write(f'  {len(ledger)} models, {field_total} fields in the ledger')
        if changed:
            self.stdout.write(self.style.SUCCESS('Updated: ' + ', '.join(changed)))
        else:
            self.stdout.write(self.style.SUCCESS('No changes: generated files already match the schema.'))

        if opts['migrate']:
            manage = Path(settings.BASE_DIR) / 'manage.py'
            for cmd in (['makemigrations', 'ocsf'], ['migrate']):
                self.stdout.write(f'$ manage.py {" ".join(cmd)}')
                result = subprocess.run([sys.executable, str(manage), *cmd], cwd=settings.BASE_DIR)
                if result.returncode:
                    raise CommandError(f'manage.py {" ".join(cmd)} failed')
        elif 'models.py' in changed:
            self.stdout.write('Next: python manage.py makemigrations ocsf && python manage.py migrate')

    def _print_findings(self, findings, show_all):
        """Summarise what was skipped or simplified, so nothing happens silently."""
        if not findings:
            self.stdout.write('  Every schema part was used as-is.')
            return
        by_code = {}
        for f in findings:
            by_code.setdefault(f['code'], []).append(f)
        self.stdout.write('  Schema parts not used as-is (full list: ocsf/generated/schema_report.md):')
        for group in GROUP_ORDER:
            for code, items in by_code.items():
                g, title = FINDING_TITLES.get(code, ('Note', code))
                if g != group:
                    continue
                style = self.style.WARNING if group in ('Left out', 'Simplified') else (lambda s: s)
                self.stdout.write(style(f'    [{group}] {title}: {len(items)}'))
                for f in (items if show_all else []):
                    where = '.'.join(p for p in (f['entity'], f['attribute']) if p)
                    self.stdout.write(f'        - {where + ": " if where else ""}{f["detail"]}')
        if not show_all:
            self.stdout.write('    (add --show-skipped to list every item here)')
