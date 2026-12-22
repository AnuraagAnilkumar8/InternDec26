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

    def test_boot_leads_to_the_city_and_feed_works(self):
        self.assertContains(self.client.get('/'), '/city/')
        html = self.client.get('/city/').content.decode()
        for place in ('Parts Market', 'The Archive', 'Ops Spire', 'Relay Mast', 'Job Board', 'Hall of Records'):
            self.assertIn(place, html)
        self.assertIn('data-mode="city"', html)
        self.client.post('/api/entities/user/records/', json.dumps({'name': 'ada'}), content_type='application/json')
        feed = self.client.get('/hud-api/feed/?after=0').json()
        self.assertTrue(feed['items'])
        newest = feed['items'][0]['id']
        self.assertEqual(self.client.get(f'/hud-api/feed/?after={newest}').json()['items'], [])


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
