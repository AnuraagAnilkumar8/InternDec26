"""
python manage.py seed_demo            add a realistic demo data set (once)
python manage.py seed_demo --clear    remove everything the demo added
python manage.py seed_demo --reset    clear, then seed again (fresh timestamps)
python manage.py seed_demo --per-type 5   entries per Component type (default 3)
python manage.py seed_demo --per-log 6    entries per other Log type (default 4)

Everything goes through the normal save path, so validation, the quest log and
the counters see the demo exactly like real entries. The demo is a small
fictional company network ("Kestrel-Voss", all on example.* domains and
documentation IP ranges): staff Users, their Devices, Network Endpoints, and
Authentication / Network Activity events spread over the last day and a half,
including a short password-spraying burst so there is something to look at.

On top of that story, every other Component type in the schema gets a few
entries too, built by ``ocsf.demo`` from the generated schema (nothing written
per type), linked to each other wherever the schema has a relationship. The
Log entries then pick up some of those Components as well, so the map and the
"used by" panels have real connections to show. Every other Log type gets a
few entries the same way, timed across the last 24 hours.

Safe to run more than once: every record the demo creates is written to a small
ledger table, so a second run does nothing and --clear removes exactly the
demo's records (and nothing you created yourself).
"""
import random
import time
from datetime import datetime, timezone

from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.models import ProtectedError

from ocsf import demo, records, registry

LEDGER = 'demo_seed_ledger'
VENDOR = 'Kestrel-Voss (demo)'

USERS = [  # name, full name, type_id (1 user, 2 admin, 4 service), has_mfa
    ('ada.lindqvist', 'Ada Lindqvist', 1, True),
    ('v.okonkwo', 'Vera Okonkwo', 2, True),
    ('k.tanaka', 'Kenji Tanaka', 1, True),
    ('m.alvarez', 'Mateo Alvarez', 1, False),
    ('s.haddad', 'Samira Haddad', 1, True),
    ('j.mbeki', 'Jonah Mbeki', 2, True),
    ('r.novak', 'Rosa Novak', 1, False),
    ('svc.backup', 'Backup service', 4, False),
]
DEVICES = [  # hostname, ip, type_id, os name, os type_id, owner index
    ('ws-ada-17', '10.20.4.17', 3, 'Windows 11 Enterprise', 100, 0),
    ('ws-vera-03', '10.20.4.3', 2, 'Windows 11 Enterprise', 100, 1),
    ('mbp-kenji', '10.20.6.41', 3, 'macOS 15', 300, 2),
    ('ws-mateo-22', '10.20.4.22', 2, 'Windows 10 Pro', 100, 3),
    ('lt-samira', '10.20.6.12', 3, 'Ubuntu 24.04', 200, 4),
    ('adm-jonah', '10.20.1.9', 2, 'Debian 12', 200, 5),
    ('lt-rosa-08', '10.20.6.8', 3, 'Windows 11 Pro', 100, 6),
    ('bkp-node-01', '10.20.9.30', 1, 'Rocky Linux 9', 200, 7),
]
SERVERS = [  # hostname, ip, port, svc, type_id
    ('dc01.kv.example', '10.20.0.5', 88, 'kerberos', 1),
    ('vpn-gw.kv.example', '10.20.0.2', 443, 'vpn', 9),
    ('files.kv.example', '10.20.0.40', 445, 'smb', 1),
    ('sso.kv.example', '10.20.0.12', 443, 'sso', 1),
]
EXTERNAL = [  # hostname, ip, port (documentation ranges only)
    ('repo.mirror.example', '198.51.100.24', 443),
    ('updates.vendor.example', '198.51.100.77', 443),
    ('cdn.assets.example', '203.0.113.15', 443),
    ('dns.resolver.example', '198.51.100.53', 53),
]
SPRAY_SOURCE = ('unknown-host', '203.0.113.66')


def _ms(dt):
    return int(dt.timestamp() * 1000)


class Command(BaseCommand):
    help = 'Add (or with --clear remove) a realistic demo data set for the dashboards, feeds and map.'

    def add_arguments(self, parser):
        parser.add_argument('--count', type=int, default=24, help='Events of each Log class to add (default 24).')
        parser.add_argument('--per-type', type=int, default=3, help='Entries per Component type (default 3).')
        parser.add_argument('--per-log', type=int, default=4,
                            help='Entries per Log type other than Authentication / Network Activity (default 4).')
        parser.add_argument('--clear', action='store_true', help='Remove the demo data and stop.')
        parser.add_argument('--reset', action='store_true', help='Remove the demo data, then seed again.')

    # ---- ledger -----------------------------------------------------------------
    def _ensure_ledger(self):
        with connection.cursor() as cur:
            cur.execute(f'CREATE TABLE IF NOT EXISTS {LEDGER} (entity VARCHAR(80) NOT NULL, pk INTEGER NOT NULL)')

    def _ledger(self):
        with connection.cursor() as cur:
            cur.execute(f'SELECT entity, pk FROM {LEDGER} ORDER BY rowid')
            return cur.fetchall()

    def _live_ledger(self):
        live = []
        for entity, pk in self._ledger():
            model = registry.model_for(entity)
            if model is not None and model.objects.filter(pk=pk).exists():
                live.append((entity, pk))
        return live

    def _snapshot(self):
        out = {}
        for ent in registry.entities():
            model = registry.model_for(ent['name'])
            out[ent['name']] = set(model.objects.values_list('pk', flat=True)) if model else set()
        return out

    # ---- entry point ------------------------------------------------------------------
    def handle(self, *args, **opts):
        self._ensure_ledger()
        if opts['clear'] or opts['reset']:
            self.clear()
            if opts['clear']:
                return
        live = self._live_ledger()
        if live:
            self.stdout.write(self.style.WARNING(
                f'Demo data is already loaded ({len(live)} records). Nothing added. '
                'Use --reset for a fresh copy or --clear to remove it.'))
            return
        with connection.cursor() as cur:
            cur.execute(f'DELETE FROM {LEDGER}')  # stale rows from a deleted database
        self.verbosity = opts.get('verbosity', 1)
        with transaction.atomic():
            rows, skipped = self.seed(max(1, opts['count']), max(1, opts['per_type']), max(1, opts['per_log']))
            # Rows go into the ledger in creation order; --clear walks it backwards.
            with connection.cursor() as cur:
                cur.executemany(f'INSERT INTO {LEDGER} (entity, pk) VALUES (%s, %s)', rows)
        self.report(rows, skipped)

    def report(self, rows, skipped):
        counts = {}
        for entity, _ in rows:
            counts[entity] = counts.get(entity, 0) + 1
        logs = {n: c for n, c in counts.items() if (registry.entity(n) or {}).get('kind') == 'event'}
        comps = {n: c for n, c in counts.items() if n not in logs}
        if self.verbosity >= 1:
            for title, group in ((f'Logs ({len(logs)} types):', logs), (f'Components ({len(comps)} types):', comps)):
                self.stdout.write(title)
                items = [f'{n[:26]:<26} {c:>3}' for n, c in sorted(group.items())]
                for k in range(0, len(items), 3):
                    self.stdout.write('  ' + '   '.join(items[k:k + 3]))
            if skipped:
                self.stdout.write(self.style.WARNING(f'Skipped {len(skipped)} type(s):'))
                for n, why in sorted(skipped.items()):
                    self.stdout.write(f'  {n}: {why}')
            else:
                self.stdout.write('Skipped: none. Every Log and Component type has demo entries.')
        self.stdout.write(self.style.SUCCESS(
            f'Demo loaded: {sum(logs.values())} Log entries across {len(logs)} Log types and '
            f'{sum(comps.values())} Component entries across {len(comps)} Component types ({len(rows)} records in all). '
            'Remove it with: python manage.py seed_demo --clear'))

    # ---- clear -------------------------------------------------------------------------
    def clear(self):
        rows = self._live_ledger()
        if not rows:
            with connection.cursor() as cur:
                cur.execute(f'DELETE FROM {LEDGER}')
            self.stdout.write('No demo data to remove.')
            return
        # Newest first: demo links only point at older entries, so one pass normally does it.
        # Repeat until nothing more can go, in case something links in another order.
        pending = list(reversed(rows))
        removed, progress = 0, True
        while pending and progress:
            progress, keep = False, []
            for entity, pk in pending:
                obj = registry.model_for(entity).objects.filter(pk=pk).first()
                if obj is None:
                    continue
                try:
                    records.delete_record(entity, obj, client={'seed': True})
                except ProtectedError:
                    keep.append((entity, pk))
                    continue
                removed += 1
                progress = True
            pending = keep
        with connection.cursor() as cur:
            cur.execute(f'DELETE FROM {LEDGER}')
            if pending:
                cur.executemany(f'INSERT INTO {LEDGER} (entity, pk) VALUES (%s, %s)', pending)
        msg = f'Removed {removed} demo records.'
        if pending:
            msg += f' Kept {len(pending)} that your own entries still link to.'
        self.stdout.write(self.style.SUCCESS(msg))

    # ---- seed --------------------------------------------------------------------------
    def _save(self, entity, data, when=None):
        if getattr(self, '_pool', None) and registry.entity(entity)['kind'] == 'event':
            data = self._enrich(entity, data, self._pool, self._rnd)
        client = {'seed': True}
        if when is not None:
            client['when'] = when
        return records.save_record(entity, data, client=client)[0].pk

    def _new_rows(self, before):
        after = self._snapshot()
        return [(name, pk) for name, pks in after.items() for pk in sorted(pks - before.get(name, set()))]

    def _components(self, rnd, now, early, pool, per_type):
        """Every Component type, built from the schema. Returns (rows in creation order, skipped)."""
        order, skipped = demo.plan()
        return self._generic(demo.Factory(rnd, now), order, skipped, pool, per_type, lambda data: early)

    def _logs(self, rnd, now, pool, per_log, exclude):
        """Every other Log type, built from the schema, linked to the demo Components."""
        comps = [e['name'] for e in registry.entities() if e['kind'] != 'event']
        order, skipped = demo.plan(lambda e: e['kind'] == 'event' and e['name'] not in exclude, available=comps)
        when = lambda data: datetime.fromtimestamp(data['time'] / 1000, tz=timezone.utc)  # noqa: E731
        return self._generic(demo.Factory(rnd, now), order, skipped, pool, per_log, when)

    def _generic(self, factory, order, skipped, pool, per_type, when):
        rows = []
        for name in order:
            made, last_problem = 0, ''
            for i in range(per_type):
                for attempt in range(4):  # a fresh random draw usually fixes a rare clash
                    data, why = demo.build(factory, name, i + attempt * per_type, pool)
                    if data is None:
                        last_problem = why
                        break
                    try:
                        pk = self._save(name, data, when(data))
                    except records.RecordError as exc:
                        err = next((x for x in exc.issues if x['level'] == 'error'), {})
                        last_problem = f'{err.get("path")}: {err.get("message")}'
                        continue
                    pool.setdefault(name, []).append(pk)
                    rows.append((name, pk))
                    made += 1
                    break
                if data is None:
                    break
            if not made:
                skipped[name] = last_problem or 'no entry passed validation'
        return rows, skipped

    def _enrich(self, entity, data, pool, rnd, chance=0.45):
        """Link a Log entry to some of the demo Components it has fields for."""
        for name, spec in registry.entity(entity)['fields'].items():
            if name in data or spec.get('deprecated') or spec['kind'] not in ('object', 'object_array'):
                continue
            ids = pool.get(spec['family'].split(':', 1)[1])
            if not ids or rnd.random() > chance:
                continue
            data[name] = rnd.choice(ids) if spec['kind'] == 'object' else rnd.sample(ids, min(2, len(ids)))
        return data

    def seed(self, count, per_type=3, per_log=4):
        rnd = random.Random(2077_19)
        now = time.time()
        span = 24 * 3600  # events spread over the last 24 hours, up to now

        def moment(i, n):
            t = now - span + span * (i + rnd.random() * 0.8) / n
            return datetime.fromtimestamp(min(t, now - 30), tz=timezone.utc)

        early = datetime.fromtimestamp(now - span - 600, tz=timezone.utc)
        self._pool = None
        before = self._snapshot()
        product = {'name': 'Sentinel Edge', 'vendor_name': VENDOR, 'version': '4.2.1', 'uid': 'kv-sentinel'}
        meta_auth = self._save('metadata', {'version': '1.10.0', 'product': product, 'log_name': 'auth-gateway'}, early)
        meta_net = self._save('metadata', {'version': '1.10.0', 'product': {**product, 'uid': 'kv-sentinel-net'},
                                           'log_name': 'netflow-collector'}, early)

        users = []
        for i, (name, full, type_id, mfa) in enumerate(USERS):
            users.append(self._save('user', {
                'name': name, 'full_name': full, 'uid': f'S-1-5-21-4410-{1100 + i}', 'type_id': type_id,
                'has_mfa': mfa, 'email_addr': f'{name}@kv.example',
                'account': {'name': name, 'uid': f'kv\\{name}'},
            }, early))
        devices, endpoints = [], []
        for host, ip, type_id, os_name, os_type, owner in DEVICES:
            devices.append(self._save('device', {
                'hostname': f'{host}.kv.example', 'name': host, 'ip': ip, 'type_id': type_id,
                'os': {'name': os_name, 'type_id': os_type}, 'owner': users[owner],
                'vendor_name': rnd.choice(['Lenovo', 'Dell', 'HP', 'Framework']) if type_id != 1 else 'Supermicro',
            }, early))
            endpoints.append(self._save('network_endpoint', {
                'hostname': f'{host}.kv.example', 'ip': ip, 'type_id': type_id, 'owner': users[owner],
            }, early))
        servers = [self._save('network_endpoint', {'hostname': h, 'ip': ip, 'port': port, 'svc_name': svc, 'type_id': t}, early)
                   for h, ip, port, svc, t in SERVERS]
        external = [self._save('network_endpoint', {'hostname': h, 'ip': ip, 'port': port}, early) for h, ip, port in EXTERNAL]
        spray = self._save('network_endpoint', {'hostname': SPRAY_SOURCE[0], 'ip': SPRAY_SOURCE[1]}, early)
        story_rows = self._new_rows(before)

        # Every other Component type, built from the schema and linked to what exists so far.
        pool = {}
        for entity, pk in story_rows:
            pool.setdefault(entity, []).append(pk)
        comp_rows, skipped = self._components(rnd, now, early, pool, per_type)
        before = self._snapshot()
        self._pool, self._rnd = pool, rnd  # from here on, Log entries also link some of these

        made = {'auth': 0, 'net': 0}
        # Authentication: ordinary sign-ins, a few typos, and one password-spraying burst.
        spray_at = max(1, count * 2 // 3)
        for i in range(count):
            when = moment(i, count)
            if i == spray_at:
                for k in range(5):
                    burst = datetime.fromtimestamp(when.timestamp() + k * 9, tz=timezone.utc)
                    last = k == 4
                    self._save('authentication', {
                        'activity_id': 1, 'severity_id': 4 if last else 3, 'status_id': 1 if last else 2,
                        'time': _ms(burst), 'metadata': meta_auth, 'user': users[7],
                        'auth_protocol_id': 1, 'logon_type_id': 3, 'is_remote': True, 'is_mfa': False,
                        'message': ('Logon succeeded after repeated failures: possible password spraying' if last
                                    else 'Logon failed: unknown user name or bad password'),
                        'status_detail': None if last else 'BAD_PASSWORD',
                        'src_endpoint': spray, 'dst_endpoint': servers[1],
                    }, burst)
                    made['auth'] += 1
                continue
            u = rnd.randrange(len(USERS) - 1)
            ok = rnd.random() > 0.18
            remote = rnd.random() < 0.35
            activity = rnd.choices([1, 2, 3], weights=[6, 2, 2])[0]
            dst = servers[1] if remote else (servers[0] if activity == 3 else servers[3])
            self._save('authentication', {
                'activity_id': activity, 'severity_id': 1 if ok else 2, 'status_id': 1 if ok else 2,
                'time': _ms(when), 'metadata': meta_auth, 'user': users[u], 'device': devices[u],
                'auth_protocol_id': 2 if activity == 3 else rnd.choice([2, 5, 6]),
                'logon_type_id': 10 if remote else rnd.choice([2, 3, 11]),
                'is_remote': remote, 'is_mfa': USERS[u][3] and ok,
                'message': {1: 'Interactive logon', 2: 'User logged off', 3: 'Kerberos ticket granted'}[activity]
                           if ok else 'Logon failed: bad password',
                'src_endpoint': endpoints[u], 'dst_endpoint': dst,
            }, when)
            made['auth'] += 1

        # Network Activity: web, updates, DNS, file shares and a backup job.
        for i in range(count):
            when = moment(i + 0.4, count)
            d = rnd.randrange(len(DEVICES))
            kind = rnd.choices(['web', 'dns', 'smb', 'backup', 'refused'], weights=[6, 3, 2, 1, 1])[0]
            if kind == 'backup':
                d = 7
            src = endpoints[d]
            dst = {'web': rnd.choice(external[:3]), 'dns': external[3], 'smb': servers[2],
                   'backup': servers[2], 'refused': rnd.choice(external[:3])}[kind]
            bytes_in = rnd.randint(4_000, 900_000) if kind != 'backup' else rnd.randint(2_000, 9_000)
            bytes_out = rnd.randint(600, 40_000) if kind != 'backup' else rnd.randint(40_000_000, 180_000_000)
            self._save('network_activity', {
                'activity_id': 5 if kind == 'refused' else rnd.choice([1, 6, 6, 2]),
                'severity_id': 2 if kind == 'refused' else 1,
                'time': _ms(when), 'metadata': meta_net, 'device': devices[d],
                'message': {'web': 'HTTPS session', 'dns': 'DNS lookup', 'smb': 'File share session',
                            'backup': 'Nightly backup upload', 'refused': 'Outbound connection refused by policy'}[kind],
                'src_endpoint': src, 'dst_endpoint': dst,
                'connection_info': {'protocol_name': 'udp' if kind == 'dns' else 'tcp',
                                    'protocol_num': 17 if kind == 'dns' else 6,
                                    'direction_id': 3 if kind in ('smb', 'backup') else 2},
                'traffic': {'bytes_in': bytes_in, 'bytes_out': bytes_out, 'bytes': bytes_in + bytes_out,
                            'packets': (bytes_in + bytes_out) // 1200 + 3},
            }, when)
            made['net'] += 1
        self._pool = None
        log_rows = self._new_rows(before)

        # Every other Log type, a few entries each, spread over the last 24 hours.
        more_rows, more_skipped = self._logs(rnd, now, pool, per_log, exclude={'authentication', 'network_activity'})
        skipped.update(more_skipped)
        return story_rows + comp_rows + log_rows + more_rows, skipped
