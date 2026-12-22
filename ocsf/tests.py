import json

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase

from . import records, registry, validation
from .schema import codegen
from .schema.loader import SchemaLoader


class LoaderTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.loader = SchemaLoader(settings.OCSF_SCHEMA_DIR, profiles=settings.OCSF_PROFILES)
        cls.resolved = cls.loader.resolve(['authentication', 'network_activity'], depth=3)

    def test_version_is_pinned(self):
        self.assertEqual(self.resolved['ocsf_version'], settings.OCSF_VERSION)

    def test_extends_chain_and_enum_merge(self):
        auth = self.resolved['events']['authentication']
        self.assertEqual(auth['class_uid'], 3002)
        self.assertEqual(auth['lineage'], ['base_event', 'iam'])
        acts = auth['attributes']['activity_id']['enum']
        # 0 / 99 come from base_event, 1 (Logon) from the class itself.
        self.assertEqual({'0', '1', '99'} <= set(acts), True)
        self.assertEqual(auth['attributes']['user']['requirement'], 'required')

    def test_profiles(self):
        auth = self.resolved['events']['authentication']['attributes']
        self.assertIn('device', auth)                      # host profile (enabled)
        self.assertEqual(auth['device'].get('profile'), 'host')
        self.assertNotIn('cloud', auth)                    # cloud profile (not enabled)
        self.assertIn('actor', auth)                       # iam re-declares it with profile: null

    def test_objects_collected_with_depth(self):
        objs = self.resolved['objects']
        for name in ('user', 'device', 'network_endpoint', 'metadata'):
            self.assertIn(name, objs)
        self.assertTrue(all(o['depth'] <= 3 for o in objs.values()))
        shallow = self.loader.resolve(['authentication'], depth=1)
        self.assertLess(len(shallow['objects']), len(objs))

    def test_out_of_scope_objects_become_json(self):
        shallow = self.loader.resolve(['authentication'], depth=1)
        user = shallow['objects']['user']['attributes']
        self.assertEqual(user['account']['base_type'], 'json_t')
        self.assertEqual(user['account']['out_of_scope_object'], 'account')


class LedgerTests(TestCase):
    def _entities(self):
        return json.loads(json.dumps(registry.ledger()))

    def test_rendering_is_deterministic(self):
        led = self._entities()
        self.assertEqual(codegen.render_models(led, '1.10.0'), codegen.render_models(led, '1.10.0'))

    def test_removed_field_is_kept_as_deprecated(self):
        old = self._entities()
        new = self._entities()
        del new['user']['fields']['name']
        merged, notes = codegen.merge_ledger(old, new)
        self.assertTrue(merged['user']['fields']['name']['deprecated'])
        self.assertIn("    name = models.TextField('Name'", codegen.render_models(merged, 'x'))
        self.assertTrue(any('user.name' in n for n in notes))

    def test_removed_entity_is_kept(self):
        old = self._entities()
        new = self._entities()
        del new['wifi']
        merged, _ = codegen.merge_ledger(old, new)
        self.assertTrue(merged['wifi']['deprecated'])
        self.assertIn('class Wifi(OcsfObject):', codegen.render_models(merged, 'x'))

    def test_type_change_keeps_old_storage(self):
        old = self._entities()
        new = self._entities()
        new['user']['fields']['name']['family'] = 'int'
        merged, _ = codegen.merge_ledger(old, new)
        self.assertEqual(merged['user']['fields']['name']['family'], 'str')
        self.assertIn('schema_conflict', merged['user']['fields']['name'])

    def test_regenerate_needs_no_migration(self):
        call_command('generate_ocsf', verbosity=0)
        call_command('makemigrations', 'ocsf', check=True, dry_run=True, verbosity=0)


class ValidationTests(TestCase):
    def test_required_and_recommended(self):
        issues = validation.validate('authentication', {})
        errs = {i['field'] for i in validation.errors(issues)}
        self.assertTrue({'user', 'metadata', 'time', 'activity_id', 'severity_id'} <= errs)
        self.assertIn('is_mfa', {i['field'] for i in validation.warnings(issues)})

    def test_types_and_enums(self):
        bad = {'ip': 'not-an-ip', 'port': 70000, 'type_id': 42, 'hostname': 5}
        codes = {i['field']: i['code'] for i in validation.errors(validation.validate('network_endpoint', bad))}
        self.assertEqual(codes['ip'], 'format')
        self.assertEqual(codes['port'], 'range')
        self.assertEqual(codes['type_id'], 'enum')
        self.assertEqual(codes['hostname'], 'type')

    def test_constraints(self):
        issues = validation.validate('user', {'email_addr': 'a@b.co'})
        self.assertIn('at_least_one', {i['code'] for i in issues})
        self.assertFalse(validation.errors(validation.validate('user', {'name': 'neo'})))

    def test_derive_fills_class_fields(self):
        data = validation.derive('authentication', {'activity_id': 1, 'severity_id': 1})
        self.assertEqual(data['class_uid'], 3002)
        self.assertEqual(data['category_uid'], 3)
        self.assertEqual(data['type_uid'], 300201)
        self.assertEqual(data['activity_name'], 'Logon')


SAMPLE_EVENT = {
    'activity_id': 1, 'severity_id': 1, 'time': 1734567890000, 'status_id': 1,
    'metadata': {'version': '1.10.0', 'product': {'name': 'Neon IdP', 'vendor_name': 'Example'}},
    'user': {'name': 'v.silver', 'uid': 'u-1'},
    'dst_endpoint': {'hostname': 'gate.example', 'ip': '10.0.0.5', 'port': 443},
    'auth_factors': [{'factor_type_id': 1}],
}


class RecordTests(TestCase):
    def test_nested_import_and_export(self):
        obj, issues = records.save_record('authentication', json.loads(json.dumps(SAMPLE_EVENT)))
        self.assertFalse(validation.errors(issues))
        self.assertEqual(obj.class_uid, 3002)
        self.assertEqual(obj.user.name, 'v.silver')
        out = records.export(obj)
        self.assertEqual(out['metadata']['product']['name'], 'Neon IdP')
        self.assertEqual(out['type_uid'], 300201)
        self.assertEqual(len(out['auth_factors']), 1)

    def test_invalid_is_rejected(self):
        with self.assertRaises(records.RecordError):
            records.save_record('authentication', {'activity_id': 1})
        self.assertEqual(registry.model_for('authentication').objects.count(), 0)

    def test_delete_protected_while_linked(self):
        from django.db.models import ProtectedError
        obj, _ = records.save_record('authentication', json.loads(json.dumps(SAMPLE_EVENT)))
        with self.assertRaises(ProtectedError):
            records.delete_record('user', obj.user)
        records.delete_record('authentication', obj)

    def test_model_clean_uses_ocsf_rules(self):
        from django.core.exceptions import ValidationError
        user = registry.model_for('user')()
        with self.assertRaises(ValidationError):
            user.full_clean()
        user.name = 'ok'
        user.full_clean()


class ApiTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        self.client.force_login(get_user_model().objects.create_user('operator', password='lantern-reach-42'))

    def test_discovery(self):
        r = self.client.get('/api/entities/').json()
        names = {e['name'] for e in r['entities']}
        self.assertTrue({'authentication', 'network_activity', 'user', 'device'} <= names)
        d = self.client.get('/api/entities/user/').json()
        self.assertTrue(any(f['ocsf'] == 'name' for f in d['fields']))
        self.assertEqual(self.client.get('/api/meta/').json()['ocsf_version'], settings.OCSF_VERSION)

    def test_crud(self):
        r = self.client.post('/api/entities/authentication/records/', SAMPLE_EVENT, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        pk = r.json()['id']
        r = self.client.put(f'/api/entities/authentication/records/{pk}/', {'message': 'hello'},
                            content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.client.get(f'/api/entities/authentication/records/{pk}/?format=ocsf').json()['message'], 'hello')
        bad = self.client.post('/api/entities/user/records/', {'email_addr': 'nope'}, content_type='application/json')
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.delete(f'/api/entities/authentication/records/{pk}/').status_code, 200)

    def test_validate_endpoint_and_graph(self):
        r = self.client.post('/api/entities/user/validate/', {'name': 'x'}, content_type='application/json').json()
        self.assertTrue(r['ok'])
        g = self.client.get('/api/graph/').json()
        self.assertTrue(any(e['source'] == 'authentication' and e['target'] == 'user' for e in g['edges']))


class FullScopeTests(TestCase):
    """The app covers every OCSF event class and object (settings: 'all' + OCSF_ALL_OBJECTS)."""

    def test_every_class_and_object_is_generated(self):
        loader = SchemaLoader(settings.OCSF_SCHEMA_DIR, profiles=settings.OCSF_PROFILES)
        events = {e['name'] for e in registry.entities('event')}
        objects = {e['name'] for e in registry.entities('object')}
        self.assertEqual(events, set(loader.concrete_events()))
        self.assertEqual(objects, set(loader.concrete_objects()))
        self.assertNotIn('_entity', objects)
        self.assertNotIn('object', objects)
        # Real distance from a Log is kept; objects no Log reaches are "standalone" (no depth).
        self.assertEqual(registry.entity('user')['depth'], 1)
        self.assertIsNone(registry.entity('firewall_rule')['depth'])

    def test_crud_on_a_newly_added_log(self):
        event = {'activity_id': 1, 'severity_id': 3, 'time': 1734681600000,
                 'metadata': {'version': '1.10.0', 'product': {'name': 'Test EDR', 'vendor_name': 'Example'}},
                 'finding_info': {'uid': 'f-1', 'title': 'Suspicious script'},
                 'evidences': [{'process': {'name': 'powershell.exe', 'pid': 4242}}]}
        obj, issues = records.save_record('detection_finding', json.loads(json.dumps(event)))
        self.assertFalse(validation.errors(issues))
        self.assertEqual(obj.type_uid, 200401)
        self.assertEqual(records.export(obj)['evidences'][0]['process']['name'], 'powershell.exe')
        with self.assertRaises(records.RecordError):
            records.save_record('file_activity', {'activity_id': 'nope'})

    def test_json_placeholder_becomes_link_only_when_empty(self):
        old = json.loads(json.dumps(registry.ledger()))
        old['sbom']['fields']['package'].update({'family': 'json', 'kind': 'json', 'out_of_scope_object': 'package'})
        new = json.loads(json.dumps(registry.ledger()))
        refuse, _ = codegen.merge_ledger(old, new, can_promote=lambda e, f: False)
        self.assertEqual(refuse['sbom']['fields']['package']['family'], 'json')
        self.assertIn('schema_conflict', refuse['sbom']['fields']['package'])
        allow, notes = codegen.merge_ledger(old, new, can_promote=lambda e, f: True)
        self.assertEqual(allow['sbom']['fields']['package']['family'], 'fk:package')
        self.assertTrue(any('sbom.package' in n for n in notes))


class SchemaCheckTests(TestCase):
    """check_schema compares the built app with the official OCSF files."""

    def _run(self, *args):
        from io import StringIO
        out = StringIO()
        try:
            call_command('check_schema', *args, stdout=out)
            return True, out.getvalue()
        except Exception:
            return False, out.getvalue()

    def test_app_matches_official_schema(self):
        ok, out = self._run('--only-problems')
        self.assertTrue(ok, out)
        self.assertIn('0 failed', out)

    def test_mismatches_are_caught(self):
        import shutil
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / 'schema'
            shutil.copytree(settings.OCSF_SCHEMA_DIR, copy, ignore=shutil.ignore_patterns('.git'))
            path = copy / 'objects' / 'user.json'
            user = json.loads(path.read_text(encoding='utf-8'))
            user['attributes']['email_addr']['requirement'] = 'required'   # importance changed
            user['attributes']['hostname'] = {'requirement': 'optional'}   # new field
            del user['attributes']['phone_number']                         # removed field
            path.write_text(json.dumps(user), encoding='utf-8')
            ok, out = self._run('--schema', str(copy), '--name', 'user', '--only-problems')
        self.assertFalse(ok)
        self.assertIn('email_addr: OCSF says required', out)
        self.assertIn('hostname: in objects/user.json but missing', out)
        self.assertIn('phone_number: in the app but not in', out)


class SchemaReportTests(TestCase):
    """generate_ocsf reports what it skips or simplifies instead of doing it silently."""

    def test_real_schema_findings(self):
        loader = SchemaLoader(settings.OCSF_SCHEMA_DIR, profiles=['host'])
        loader.resolve(['authentication', 'network_activity'], depth=3)
        found = {(f['code'], f['entity'], f['attribute']) for f in loader.report()}
        self.assertIn(('deprecated_attribute', 'device', 'imei'), found)
        self.assertIn(('deprecated_attribute', 'network_activity', 'is_src_dst_assignment_known'), found)
        self.assertIn(('profile_off', 'authentication', 'cloud'), found)
        self.assertIn(('generic_object', 'authentication', 'unmapped'), found)
        self.assertIn(('ignored_key', '', 'observable'), found)
        self.assertIn(('extensions_not_loaded', '', ''), found)
        self.assertTrue(any(c == 'out_of_scope_link' for c, _, _ in found))

    def test_tricky_parts_are_reported_not_hidden(self):
        import shutil
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'schema'
            shutil.copytree(settings.OCSF_SCHEMA_DIR, root, ignore=shutil.ignore_patterns('.git'))
            d = json.loads((root / 'dictionary.json').read_text(encoding='utf-8'))
            d['attributes']['mystery'] = {'caption': 'Mystery', 'description': '', 'type': 'mystery_t'}
            (root / 'dictionary.json').write_text(json.dumps(d), encoding='utf-8')
            u = json.loads((root / 'objects' / 'user.json').read_text(encoding='utf-8'))
            u['attributes']['mystery'] = {'requirement': 'optional'}
            u['attributes']['name']['requirement'] = 'mandatory'
            u['constraints'] = {'exactly_two': ['name', 'uid']}
            (root / 'objects' / 'user.json').write_text(json.dumps(u), encoding='utf-8')
            (root / 'objects' / 'nameless.json').write_text('{"caption": "No name"}', encoding='utf-8')
            loader = SchemaLoader(root, profiles=['host'])
            loader.resolve(['authentication'], depth=1)
            found = {(f['code'], f['entity'], f['attribute']) for f in loader.report()}
        self.assertIn(('unknown_type', 'user', 'mystery'), found)
        self.assertIn(('bad_requirement', 'user', 'name'), found)
        self.assertIn(('unsupported_constraint', 'user', ''), found)
        self.assertIn(('file_without_name', '', ''), found)
