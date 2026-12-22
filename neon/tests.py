import json

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase

from .models import AchievementUnlock, Activity


class SignedInTestCase(TestCase):
    """Every page needs a signed-in user now."""
    def setUp(self):
        self.user = get_user_model().objects.create_user('operator', password='lantern-reach-42')
        self.client.force_login(self.user)


class PageTests(SignedInTestCase):
    PAGES = ['/', '/city/', '/hud/', '/logs/', '/components/', '/logs/authentication/', '/components/user/',
             '/entry/user/new/', '/entry/authentication/new/?tutorial=1', '/map/', '/quests/', '/achievements/']

    def test_pages_render(self):
        for url in self.PAGES:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)

    def test_every_screen_has_title_and_purpose(self):
        for url in self.PAGES[1:]:
            html = self.client.get(url).content.decode()
            self.assertIn('<h1>', html, url)
            self.assertRegex(html, r'class="purpose">[^<]{10,}', url)

    def test_unknown_things_404(self):
        self.assertEqual(self.client.get('/logs/user/').status_code, 404)   # a Component is not a Log
        self.assertEqual(self.client.get('/entry/user/99/').status_code, 404)


class GameplayTests(SignedInTestCase):
    def test_save_feeds_quest_log_and_achievements(self):
        r = self.client.post('/api/entities/user/records/',
                             json.dumps({'name': 'ada', '_client': {'tutorial': True, 'attempt_errors': 0}}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 201)
        self.assertTrue(Activity.objects.filter(kind='create', entity='user').exists())
        keys = set(AchievementUnlock.objects.values_list('key', flat=True))
        self.assertTrue({'first_entry', 'mission_zero'} <= keys)
        progress = self.client.get('/hud-api/progress/').json()
        self.assertEqual(progress['hud']['total_entries'], 1)
        self.assertTrue(progress['new_achievements'])
        # Reading progress changes nothing; the page confirms what it showed.
        self.assertTrue(self.client.get('/hud-api/progress/').json()['new_achievements'])
        keys = [a['key'] for a in progress['new_achievements']]
        self.client.post('/hud-api/progress/seen/', json.dumps({'keys': keys}), content_type='application/json')
        self.assertFalse(self.client.get('/hud-api/progress/').json()['new_achievements'])  # shown once

    def test_delete_needs_post_and_is_refused_while_linked(self):
        call_command('seed_demo', count=1, verbosity=0)
        from ocsf import registry
        user = registry.model_for('user').objects.first()
        self.assertEqual(self.client.get(f'/entry/user/{user.pk}/delete/').status_code, 405)
        r = self.client.post(f'/entry/user/{user.pk}/delete/', follow=True)
        self.assertTrue(registry.model_for('user').objects.filter(pk=user.pk).exists())
        self.assertContains(r, 'Not deleted')

    def test_explorer_achievement(self):
        from ocsf import registry
        logs = [e['name'] for e in registry.entities('event')]
        self.assertGreater(len(logs), 10)
        for name in logs[:10]:
            self.client.get(f'/logs/{name}/')
        self.assertTrue(AchievementUnlock.objects.filter(key='scout').exists())
        self.assertFalse(AchievementUnlock.objects.filter(key='explorer').exists())
        for name in logs[10:]:
            self.client.get(f'/logs/{name}/')
        self.assertTrue(AchievementUnlock.objects.filter(key='explorer').exists())


class RoundTwoTests(SignedInTestCase):
    """Fixes from the 2026-12-19 review (NEON_CHANGES.md points 11, 13, 19, 20)."""

    def test_seed_demo_is_idempotent_and_clearable(self):
        from ocsf import registry
        call_command('seed_demo', count=3, verbosity=0)
        auth = registry.model_for('authentication')
        n = auth.objects.count()
        self.assertGreaterEqual(n, 3)
        call_command('seed_demo', count=3, verbosity=0)          # second run adds nothing
        self.assertEqual(auth.objects.count(), n)
        self.assertTrue(Activity.objects.filter(demo=True).exists())
        self.assertFalse(AchievementUnlock.objects.exists())     # demo never earns achievements
        hud = self.client.get('/hud-api/progress/').json()['hud']
        self.assertEqual((hud['xp'], hud['level']), (0, 1))       # ... or points
        call_command('seed_demo', clear=True, verbosity=0)
        self.assertEqual(auth.objects.count(), 0)
        self.assertEqual(registry.model_for('user').objects.count(), 0)
        self.assertFalse(Activity.objects.filter(demo=True).exists())

    def test_seed_demo_covers_every_component_and_validates(self):
        from ocsf import registry, validation
        call_command('seed_demo', count=2, per_type=2, per_log=1, verbosity=0)
        for ent in registry.entities():
            model = registry.model_for(ent['name'])
            self.assertGreaterEqual(model.objects.count(), 1 if ent['kind'] == 'event' else 2, ent['name'])
            for obj in model.objects.all():
                errs = validation.errors(validation.validate(ent['name'], obj.ocsf_values(include_m2m=True)))
                self.assertFalse(errs, f'{ent["name"]} #{obj.pk}: {errs[:1]}')
        call_command('seed_demo', clear=True, verbosity=0)
        self.assertEqual(sum(registry.model_for(e['name']).objects.count() for e in registry.entities()), 0)

    def test_clean_streak_resets_on_blocked_save(self):
        from . import achievements
        for i in range(6):
            Activity.objects.create(kind='create', entity='user', label=f'u{i}')
        Activity.objects.create(kind='fail', entity='user', errors=2)
        for i in range(3):
            Activity.objects.create(kind='create', entity='user', label=f'v{i}')
        Activity.objects.create(kind='create', entity='user', label='retry', errors=1)
        self.assertEqual(achievements._clean_streak(), 6)
        achievements.evaluate()
        self.assertFalse(AchievementUnlock.objects.filter(key='flawless').exists())

    def test_integrity_counts_match_required_list(self):
        from ocsf import validation
        data, issues = __import__('ocsf.records', fromlist=['check']).check('authentication', {})
        score = validation.integrity('authentication', data)
        required = [i for i in issues if i['level'] == 'error' and i['field'] not in ('type_uid',)]
        # every check not done is exactly one fixable error
        self.assertEqual(score['required_total'] - score['required_done'], len(required))
        self.assertEqual(score['auto'], 3)

    def test_plural_everywhere(self):
        from .templatetags.neon_tags import count_noun
        self.assertEqual(count_noun(1, 'entry,entries'), '1 entry')
        self.assertEqual(count_noun(0, 'entry,entries'), '0 entries')
        r = self.client.post('/api/entities/user/records/', json.dumps({'name': 'ada'}), content_type='application/json')
        self.assertEqual(r.status_code, 201)
        for url in ('/hud/', '/components/', '/entry/authentication/new/'):
            self.assertNotIn('1 entries', self.client.get(url).content.decode(), url)

    def test_front_page_and_activity_feed(self):
        for url in ('/', '/city/'):                              # /city/ is the old address
            html = self.client.get(url).content.decode()
            for source in ('Linux server', 'Firewall', 'Windows PC', 'Cloud account', 'Web server'):
                self.assertIn(source, html)
        self.client.post('/api/entities/user/records/', json.dumps({'name': 'ada'}), content_type='application/json')
        feed = self.client.get('/hud-api/feed/?after=0').json()
        self.assertTrue(feed['items'])
        newest = feed['items'][0]['id']
        self.assertEqual(self.client.get(f'/hud-api/feed/?after={newest}').json()['items'], [])


class FrontPageSampleTests(SignedInTestCase):
    """The front page's sample translations must be real OCSF, not just look like it."""

    def test_samples_pass_real_validation_and_every_mark_is_mapped(self):
        from ocsf import records, validation
        from . import samples
        for s in samples.SAMPLES:
            data, issues = records.check(s['entity'], samples.record(s))
            self.assertEqual(validation.errors(issues), [], s['key'])
            self.assertEqual(data['type_uid'], data['class_uid'] * 100 + data['activity_id'])
            marked = {p for m in samples.MARK.finditer(s['raw']) for p in m[1].split(',')}
            self.assertEqual(marked, {f[0] for f in s['fields']}, s['key'])
        shown = [r['path'] for d in samples.page_data()['samples'] for g in d['groups'] for r in g['rows']]
        self.assertEqual(len(shown), sum(len(s['fields']) for s in samples.SAMPLES))   # no row falls outside a group

    def test_previous_front_page_is_kept(self):
        self.assertContains(self.client.get('/home-classic/'), 'home_classic.js')

    def test_samples_save_through_the_import(self):
        from . import samples
        for s in samples.page_data()['samples']:
            r = self.client.post(f'/api/entities/{s["entity"]}/records/', json.dumps({**s['record'], '_client': {'imported': True}}),
                                 content_type='application/json')
            self.assertEqual(r.status_code, 201, r.content)
            self.assertContains(self.client.get(f'/entry/{s["entity"]}/{r.json()["id"]}/'), 'Sample: ')
        self.assertEqual(Activity.objects.filter(kind='import').count(), 4)


class ReadLogTests(SignedInTestCase):
    """The front page's reader must put real logs in the right OCSF fields."""

    def read(self, raw, **more):
        r = self.client.post('/hud-api/read-log/', json.dumps({'raw': raw, **more}), content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()
        for row in data['rows']:
            self.assertEqual(raw[row['start']:row['end']], row['raw'])
        return data, {row['path']: row['value'] for row in data['rows']}

    def test_reads_every_sample_exactly_like_the_hand_made_mapping(self):
        from . import samples
        for s in samples.SAMPLES:
            data, got = self.read(samples.MARK.sub(r'\2', s['raw']))
            self.assertEqual(data['entity'], s['entity'], s['key'])
            self.assertEqual(got, {path: value for path, value, _ in s['fields']}, s['key'])
            self.assertEqual(data['problems'], [], s['key'])

    def test_reads_other_formats(self):
        cases = [
            ('http_activity', '10.0.0.4 - bob [22/Dec/2026:09:18:20 +0000] "GET /a?b=1 HTTP/1.1" 404 12 "-" "curl/8"',
             {'src_endpoint.ip': '10.0.0.4', 'http_request.url.path': '/a', 'http_request.url.query_string': 'b=1', 'http_response.code': 404, 'status_id': 2, 'activity_id': 3}),
            ('network_activity', 'CEF:0|Acme|Wall|1|100|Connection denied|7|src=10.0.0.4 spt=1232 dst=10.0.0.5 dpt=443 msg=Policy 7 said no rt=1766394842000',
             {'dst_endpoint.port': 443, 'message': 'Policy 7 said no', 'status_id': 2, 'time': 1766394842000}),
            ('network_activity', 'date=2026-12-22 time=09:14:02 srcip=10.0.0.4 dstip=8.8.8.8 dstport=53 action="deny"', {'time': 1797930842000, 'activity_id': 5}),
            ('authentication', 'Dec 22 09:14:07 web-01 sshd[1]: Failed password for invalid user admin from 10.0.0.4 port 40 ssh2', {'user.name': 'admin', 'status_id': 2}),
            ('process_activity', '<Event><EventID>4688</EventID><Computer>PC1</Computer><Data Name="NewProcessId">0x1a</Data><Data Name="NewProcessName">C:\\Windows\\cmd.exe</Data></Event>',
             {'process.pid': 26, 'process.name': 'cmd.exe', 'device.hostname': 'PC1'}),
            ('dns_activity', '{"ts": 1766394842, "id.orig_h": "10.0.0.9", "query": "files.example.net"}', {'query.hostname': 'files.example.net', 'src_endpoint.ip': '10.0.0.9'}),
        ]
        for entity, raw, want in cases:
            data, got = self.read(raw)
            self.assertEqual(data['entity'], entity, raw)
            self.assertEqual({k: got.get(k) for k in want}, want, raw)

    def test_pieces_can_be_placed_and_taken_out(self):
        from . import samples
        raw = next(t['raw'] for t in samples.TRY if t['key'] == 'firewall')
        data, _ = self.read(raw)
        self.assertEqual([b['text'] for b in data['left']], ['fw-edge-01'])
        bit = data['left'][0]
        data, got = self.read(raw, place=[{'path': 'device.hostname', 'start': bit['start'], 'end': bit['end']}])
        self.assertEqual((got['device.hostname'], data['left'], data['problems']), ('fw-edge-01', [], []))
        data, got = self.read(raw, drop=['src_endpoint.ip'])
        self.assertNotIn('src_endpoint.ip', got)
        self.assertIn('203.0.113.24', [b['text'] for b in data['left']])
        data, got = self.read(raw, place=[{'path': 'dst_endpoint.port', 'start': bit['start'], 'end': bit['end']}])
        self.assertIn('does not fit', data['problems'][0])
        self.assertEqual(got['dst_endpoint.port'], 22)

    def test_every_event_type_can_be_chosen_and_nonsense_is_not_guessed(self):
        from ocsf import registry
        from . import readlog
        for ent in registry.entities('event'):
            self.assertEqual(readlog.read('user=ada src=10.0.0.4 odd=1', ent['name'])['entity'], ent['name'])
        for raw in ('hello there', 'temp=21 fan=3 rack=b7', '{', '<', '"', ''):
            self.assertEqual(readlog.read(raw)['entity'], '', raw)

    def test_bad_requests_are_refused(self):
        for body in ('nope', '[]', '{}', json.dumps({'raw': 'x' * 10_001}), json.dumps({'raw': 'x', 'entity': 'user'}), json.dumps({'raw': 5}),
                     json.dumps({'raw': 'abc', 'place': [{'path': 'time', 'start': 0, 'end': 9}]})):
            self.assertEqual(self.client.post('/hud-api/read-log/', body, content_type='application/json').status_code, 400, body[:40])
        self.assertEqual(self.client.get('/hud-api/read-log/').status_code, 405)

    def test_a_pasted_log_can_be_saved(self):
        from . import samples
        for t in samples.TRY:
            data, _ = self.read(t['raw'])
            r = self.client.post(f'/api/entities/{data["entity"]}/records/', json.dumps({**data['record'], '_client': {'imported': True}}), content_type='application/json')
            self.assertEqual(r.status_code, 201, (t['key'], r.content))


class SecurityTests(TestCase):
    """Fixes from the 2026-12-20 security review."""

    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user('operator', password='lantern-reach-42')

    def signed_in(self):
        self.client.force_login(self.user)
        return self.client

    def test_everything_needs_sign_in(self):
        for url in ('/', '/city/', '/hud/', '/logs/', '/entry/user/new/', '/map/'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertTrue(r['Location'].startswith('/signin/'), url)
        for url in ('/api/entities/', '/api/entities/user/records/', '/hud-api/feed/', '/hud-api/progress/'):
            self.assertEqual(self.client.get(url).status_code, 401, url)
        self.assertEqual(self.client.get('/signin/').status_code, 200)
        self.assertEqual(self.client.get('/admin/').status_code, 302)

    def test_sign_in_locks_after_repeated_failures(self):
        for _ in range(5):
            self.assertEqual(self.client.post('/signin/', {'username': 'operator', 'password': 'wrong'}).status_code, 200)
        r = self.client.post('/signin/', {'username': 'operator', 'password': 'lantern-reach-42'})
        self.assertEqual(r.status_code, 429)                      # right password, but locked
        self.assertNotIn('_auth_user_id', self.client.session)
        cache.clear()
        r = self.client.post('/signin/', {'username': 'operator', 'password': 'lantern-reach-42'})
        self.assertEqual(r.status_code, 302)

    def test_sign_in_ignores_offsite_next(self):
        r = self.client.post('/signin/?next=https://evil.example/', {'username': 'operator', 'password': 'lantern-reach-42',
                                                                     'next': 'https://evil.example/'})
        self.assertEqual(r.status_code, 302)
        self.assertNotIn('evil.example', r['Location'])

    def test_first_account_setup_only_from_this_computer(self):
        get_user_model().objects.all().delete()
        self.assertRedirects(self.client.get('/signin/'), '/signin/setup/', fetch_redirect_response=False)
        remote = Client(REMOTE_ADDR='192.168.1.50')
        r = remote.post('/signin/setup/', {'username': 'intruder', 'password1': 'Zx9!long-pass', 'password2': 'Zx9!long-pass'})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(get_user_model().objects.exists())
        r = self.client.post('/signin/setup/', {'username': 'owner', 'password1': 'Zx9!long-pass', 'password2': 'Zx9!long-pass'})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(get_user_model().objects.get(username='owner').is_superuser)
        self.assertEqual(self.client.get('/signin/setup/').status_code, 302)   # closed once an account exists

    def test_bad_numbers_are_handled(self):
        c = self.signed_in()
        for q in ('limit=abc', 'limit=-1', 'limit=99999999', 'q=99999999999999999999999'):
            self.assertEqual(c.get(f'/api/entities/user/records/?{q}').status_code, 200, q)
        for body in ('{"kind":"fail","errors":"abc"}', '[1,2]', '"x"', 'not json'):
            r = c.post('/hud-api/track/', body, content_type='application/json')
            self.assertIn(r.status_code, (200, 400), body)

    def test_browser_cannot_mark_entries_as_demo(self):
        c = self.signed_in()
        r = c.post('/api/entities/user/records/', json.dumps({'name': 'eve', '_client': {'seed': True, 'when': '2001-01-01', 'nested': True}}),
                   content_type='application/json')
        self.assertEqual(r.status_code, 201)
        act = Activity.objects.get(kind='create', entity='user')
        self.assertFalse(act.demo)
        self.assertEqual(act.created_at.year >= 2026, True)

    def test_security_headers(self):
        r = self.signed_in().get('/city/')
        csp = r['Content-Security-Policy']
        self.assertIn("script-src 'self' 'nonce-", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        nonce = csp.split("'nonce-")[1].split("'")[0]
        self.assertIn(f'nonce="{nonce}"', r.content.decode())
        self.assertEqual(r['X-Frame-Options'], 'DENY')

    def test_writes_need_csrf_token(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.user)
        r = strict.post('/api/entities/user/records/', '{"name":"x"}', content_type='application/json')
        self.assertEqual(r.status_code, 403)


class MapAndDashboardTests(SignedInTestCase):
    def test_map_links_match_the_api_graph_both_ways(self):
        """Every link the API reports shows up from both of its ends, and nothing extra does."""
        from ocsf import registry
        edges = {(e['source'], e['label'], e['target']) for e in self.client.get('/api/graph/').json()['edges']}
        out, into = set(), set()
        for ent in registry.entities():
            d = self.client.get(f'/hud-api/links/{ent["name"]}/').json()
            out |= {(ent['name'], o['field'], o['name']) for o in d['out']}
            into |= {(i['name'], f, ent['name']) for g in d['in'] for i in g['items'] for f in i['fields']}
        self.assertEqual(out, edges)
        self.assertEqual(into, {e for e in edges if e[0] != e[2]})     # a link to itself is listed once, under "Links to"
        self.assertEqual(self.client.get('/hud-api/links/nope/').status_code, 404)

    def test_picture_draws_few_parts_and_every_required_one(self):
        from ocsf import registry
        from . import picture
        icons = open(picture.__file__.replace('picture.py', 'templates/neon/partials/icons.html'), encoding='utf-8').read()
        for ent in registry.entities():
            self.assertIn(f'id="i-{picture.look(ent["name"])[1]}"', icons, ent['name'])
            out = self.client.get(f'/hud-api/links/{ent["name"]}/').json()['out']
            drawn = [o for o in out if o['drawn']]
            self.assertLessEqual(len(drawn), picture.LIMIT, ent['name'])
            self.assertTrue(all(o['drawn'] for o in out if o['requirement'] == 'required'), ent['name'])
            self.assertEqual(bool(drawn), bool(out), ent['name'])
            zones = {o['zone'] for o in drawn}
            for zone in zones if len(zones) > 1 else ():            # one kind only: drawn as a ring
                self.assertLessEqual(sum(o['zone'] == zone for o in drawn), 4, ent['name'])

    def test_map_opens_on_the_asked_type_or_authentication(self):
        self.assertEqual(self.client.get('/map/').context['focus'], 'authentication')
        self.assertEqual(self.client.get('/map/?focus=user').context['focus'], 'user')
        self.assertEqual(self.client.get('/map/?focus=<script>').context['focus'], 'authentication')

    def test_dashboard_tracks_exploring_and_the_next_goal(self):
        r = self.client.get('/hud/')
        self.assertEqual((r.context['seen'], r.context['goal']['key']), (0, 'first_entry'))
        self.client.get('/logs/authentication/')
        r = self.client.get('/hud/')
        self.assertEqual(r.context['seen'], 1)
        self.assertEqual({t['name']: t['seen'] for t in r.context['tiles'] if t['seen']}, {'iam': 1})

    def test_dashboard_when_everything_is_earned(self):
        from . import achievements
        for a in achievements.ACHIEVEMENTS:
            AchievementUnlock.objects.create(key=a.key)
        self.assertContains(self.client.get('/hud/'), 'Every achievement earned')
        from .views import GOAL_ACTION
        self.assertEqual(set(GOAL_ACTION), {a.key for a in achievements.ACHIEVEMENTS})

    def test_category_latest(self):
        call_command('seed_demo', count=2, verbosity=0)
        recs = self.client.get('/hud-api/category/iam/').json()['records']
        self.assertTrue(0 < len(recs) <= 5)
        self.assertEqual(self.client.get(recs[0]['url']).status_code, 200)
        self.assertEqual(self.client.get('/hud-api/category/nope/').status_code, 404)
