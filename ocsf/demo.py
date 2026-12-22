"""
Schema-driven demo data: realistic sample entries for every Component type.

Nothing here is written per entity. ``plan()`` reads the generated ledger
(``registry``) and works out an order in which every Component can be created
(whatever a type *requires* comes first). ``Factory`` then fills each field
from its OCSF type and attribute name: an ``ip_t`` gets a private address,
a ``*_time`` gets a timestamp from the last day, an enum gets one of its real
options, and so on. Links only ever point at entries created earlier, so the
demo forms a one-way graph and ``seed_demo --clear`` can always take it apart
again in reverse order.

A small table of name hints makes the most visible Components read well
(an OS called "Ubuntu 24.04 LTS" rather than "Halcyon OS"); any type without
a hint still gets a sensible generic value, so new schema types just work.
"""
from __future__ import annotations

import base64
import heapq
import uuid
from datetime import datetime, timezone

from . import registry, validation

DOMAIN = 'kv.example'
PEOPLE = [('Ada', 'Lindqvist'), ('Vera', 'Okonkwo'), ('Kenji', 'Tanaka'), ('Mateo', 'Alvarez'),
          ('Samira', 'Haddad'), ('Jonah', 'Mbeki'), ('Rosa', 'Novak'), ('Lin', 'Achterberg'),
          ('Omar', 'Farouk'), ('Ines', 'Carvalho'), ('Tomasz', 'Wolski'), ('Priya', 'Raman')]
CODENAMES = ['Halcyon', 'Kestrel', 'Meridian', 'Cobalt', 'Juniper', 'Aster', 'Basalt', 'Tamarack', 'Corvid']
DEPARTMENTS = ['Finance', 'Platform Engineering', 'Security Operations', 'People Ops', 'Sales', 'Legal']
TITLES = ['Financial Analyst', 'Site Reliability Engineer', 'SOC Analyst II', 'HR Partner', 'Account Executive']
CITIES = [('Oslo', 'NO', 'Europe', '0150', 59.9139, 10.7522), ('Rotterdam', 'NL', 'Europe', '3011', 51.9244, 4.4777),
          ('Austin', 'US', 'North America', '78701', 30.2672, -97.7431), ('Nairobi', 'KE', 'Africa', '00100', -1.2921, 36.8219)]
USER_AGENTS = ['Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36',
               'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15',
               'curl/8.9.1']
PROCESSES = ['svchost.exe', 'powershell.exe', 'sshd', 'chrome.exe', 'backup-agent', 'lsass.exe', 'python3']
FILES = [('quarterly-forecast.xlsx', 'C:\\Users\\ada.lindqvist\\Documents'), ('backup-agent', '/usr/local/bin'),
         ('invoice_8841.pdf', 'C:\\Users\\m.alvarez\\Downloads'), ('sshd_config', '/etc/ssh'),
         ('update.ps1', 'C:\\ProgramData\\KV\\Scripts'), ('libssl.so.3', '/usr/lib/x86_64-linux-gnu')]
COMMANDS = ['powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\\ProgramData\\KV\\Scripts\\update.ps1',
            '/usr/local/bin/backup-agent --target files.kv.example --incremental',
            'C:\\Windows\\System32\\svchost.exe -k netsvcs -p', '/usr/sbin/sshd -D']

# Friendly values for ``name`` on the most visible Components. Everything else falls back to a generic name.
NAME_HINTS = {
    'os': ['Windows 11 Enterprise', 'Ubuntu 24.04 LTS', 'macOS 15 Sequoia', 'Rocky Linux 9.4'],
    'product': ['Sentinel Edge', 'Falconer EDR', 'Lattice Firewall', 'Northwind SSO'],
    'group': ['Domain Admins', 'Finance-RW', 'VPN-Users', 'SRE On-Call'],
    'organization': ['Kestrel-Voss Ltd', 'Kestrel-Voss Finance', 'Kestrel-Voss Labs'],
    'application': ['Payroll Portal', 'Grafana', 'Jira Service Desk', 'Expense Tracker'],
    'service': ['kerberos', 'vpn-gateway', 'smb-files', 'sso-idp'],
    'policy': ['Require MFA for remote sign-in', 'Block legacy auth', 'Egress allow-list v3'],
    'location': ['Oslo HQ', 'Rotterdam DC', 'Austin office'],
    'cloud': ['aws', 'azure', 'gcp'],
    'database': ['payroll_prod', 'inventory', 'auth_sessions'],
    'databucket': ['kv-backups-eu', 'kv-logs-archive', 'kv-public-assets'],
    'container': ['api-gateway', 'auth-worker', 'redis-cache'],
    'image': ['kv/api-gateway', 'kv/auth-worker', 'library/redis'],
    'malware': ['Emotet', 'QakBot', 'AgentTesla'],
    'certificate': ['vpn-gw.kv.example', 'sso.kv.example', '*.kv.example'],
    'role': ['ReadOnlyAuditor', 'BackupOperator', 'NetworkAdmin'],
    'iam_role': ['ReadOnlyAuditor', 'BackupOperator', 'NetworkAdmin'],
    'account': ['kv-production', 'kv-staging', 'kv-sandbox'],
    'device': ['ws-ada-17', 'adm-jonah', 'bkp-node-01'],
    'network_interface': ['eth0', 'Ethernet 2', 'wlan0'],
    'peripheral_device': ['Logitech MX Keys', 'YubiKey 5 NFC', 'Dell U2723QE'],
    'kill_chain_phase': ['Reconnaissance', 'Delivery', 'Exploitation'],
    'job': ['nightly-backup', 'patch-tuesday', 'log-rotate'],
    'web_resource': ['/api/v2/payroll', '/admin/users', '/static/app.js'],
    'resource_details': ['payroll-db', 'files-share', 'vpn-gateway'],
    'campaign': ['Operation Glass Harbor', 'Winter Invoice Wave'],
    'threat_actor': ['FIN-Corvid', 'Harbor Spider'],
}


def _slug(text):
    return ''.join(c if c.isalnum() else '-' for c in text.lower()).strip('-')


def _sentence(caption):
    return f'{caption} recorded by Sentinel Edge on {DOMAIN}'


class Factory:
    """Builds field values. ``rnd`` is a seeded random.Random, so runs are repeatable."""

    def __init__(self, rnd, now):
        self.rnd = rnd
        self.now = now  # unix seconds

    # ---- low-level generators --------------------------------------------------
    def ip(self):
        return f'10.20.{self.rnd.randint(0, 9)}.{self.rnd.randint(2, 250)}'

    def mac(self):
        return ':'.join(f'{self.rnd.randint(0, 255):02x}' for _ in range(6))

    def hexstr(self, n):
        return ''.join(self.rnd.choice('0123456789abcdef') for _ in range(n))

    def uuid(self):
        return str(uuid.UUID(int=self.rnd.getrandbits(128), version=4))

    def ms(self, future=False, days=1.0):
        span = days * 86400 * self.rnd.random()
        return int((self.now + span if future else self.now - span) * 1000)

    def person(self, i):
        return PEOPLE[(i * 5 + self.rnd.randint(0, 2)) % len(PEOPLE)]

    def username(self, i):
        first, last = self.person(i)
        return f'{first[0].lower()}.{last.lower()}'

    # ---- per field --------------------------------------------------------------
    def value(self, ent, name, spec, i, data):
        """A value for one field, or None if there is no confident generator for it."""
        kind = spec['kind']
        if kind == 'enum':
            return self.enum(spec)
        if kind == 'enum_array':
            keys = self._enum_keys(spec)
            picks = self.rnd.sample(keys, min(len(keys), self.rnd.randint(1, 2)))
            return [int(k) if spec['family'] == 'int' else k for k in picks]
        if kind == 'json':
            return {'source': 'Sentinel Edge', 'reputation': self.rnd.choice(['clean', 'suspicious']),
                    'score': self.rnd.randint(1, 99)}
        if kind == 'primitive_array':
            one = self.scalar(ent, name.removesuffix('s') if name.endswith('s') else name, spec, i, data)
            if one is None:
                return None
            more = self.scalar(ent, name, spec, i + 1, data)
            return [one] if more in (None, one) else [one, more]
        return self.scalar(ent, name, spec, i, data)

    def _enum_keys(self, spec):
        keys = list(spec['enum'])
        nice = [k for k in keys if k not in ('0', '99', '-1')]
        return nice or keys

    def enum(self, spec):
        key = self.rnd.choice(self._enum_keys(spec))
        return int(key) if spec['family'] == 'int' else key

    def scalar(self, ent, name, spec, i, data):
        t, base, r = spec.get('type'), spec.get('base_type'), self.rnd
        n = name.lower()
        # 1. By OCSF data type.
        if t == 'ip_t':
            return self.ip()
        if t == 'mac_t':
            return self.mac()
        if t == 'uuid_t':
            return self.uuid()
        if t == 'email_t':
            return f'{self.username(i)}@{DOMAIN}'
        if t == 'hostname_t':
            return f'{r.choice(["ws", "srv", "lt", "adm"])}-{self.username(i).split(".")[1]}-{r.randint(2, 40):02d}.{DOMAIN}'
        if t == 'url_t':
            return f'https://{r.choice(["portal", "sso", "files", "api"])}.{DOMAIN}/{r.choice(["login", "v2/payroll", "reports/q3", "health"])}'
        if t == 'port_t' or n == 'port':
            return r.choice([22, 53, 88, 389, 443, 445, 3389, 8443])
        if t == 'subnet_t':
            return f'10.20.{r.randint(0, 9)}.0/24'
        if t == 'username_t':
            return self.username(i)
        if t == 'process_name_t':
            return PROCESSES[(i + r.randint(0, 3)) % len(PROCESSES)]
        if t == 'file_name_t':
            return FILES[i % len(FILES)][0]
        if t == 'file_path_t':
            fname, folder = FILES[i % len(FILES)]
            sep = '\\' if '\\' in folder else '/'
            return f'{folder}{sep}{fname}'
        if t == 'file_hash_t':
            algo = str(registry.entity(ent)['fields'].get('algorithm_id', {}).get('enum', {})
                       .get(str(data.get('algorithm_id')), {}).get('caption', ''))
            size = 32 if 'MD5' in algo else 40 if 'SHA-1' in algo else 128 if '512' in algo else 64
            return self.hexstr(size)
        if t == 'bytestring_t':
            return base64.b64encode(bytes(r.getrandbits(8) for _ in range(17))).decode()  # 17 bytes -> padded
        if t == 'resource_uid_t':
            return f'arn:aws:iam::4410{r.randint(10000000, 99999999)}:role/{_slug(ent)}-{i + 1}'
        if base == 'string_t' and n.endswith('_time'):
            return datetime.fromtimestamp(self.ms() / 1000, tz=timezone.utc).isoformat(timespec='seconds')
        if t == 'timestamp_t' or ((n.endswith('_time') or n == 'time') and base in ('integer_t', 'long_t')):
            future = any(w in n for w in ('expiration', 'next_', 'leave_'))
            return self.ms(future=future, days=30 if future or 'hire' in n or 'created' in n else 1)
        if base == 'boolean_t':
            return r.random() < 0.4 if n.startswith('is_') else r.random() < 0.6
        if base in ('integer_t', 'long_t'):
            return self.integer(n)
        if base == 'float_t':
            return self.floating(n)
        if base != 'string_t':
            return None
        return self.text(ent, n, spec, i, data)

    def integer(self, n):
        r = self.rnd
        if 'pid' in n:
            return r.randint(400, 32000)
        if 'byte' in n or n.endswith('size') or n == 'throughput':
            return r.randint(2_000, 9_000_000)
        if 'packet' in n or 'chunk' in n:
            return r.randint(3, 8_000)
        if 'duration' in n or 'latency' in n or n.endswith('_dur'):
            return r.randint(12, 90_000)
        if 'score' in n or 'percent' in n:
            return r.randint(5, 95)
        if n == 'ttl' or 'ttl' in n:
            return r.choice([64, 128, 300, 3600])
        if 'offset' in n and 'timezone' in n:
            return r.choice([0, 60, -300])
        if 'line' in n or 'column' in n or 'number' in n or 'index' in n:
            return r.randint(1, 420)
        if 'signal' in n or 'rssi' in n or 'noise' in n:
            return -r.randint(30, 90)
        if 'ram' in n or 'vram' in n:
            return r.choice([8192, 16384, 32768])
        if 'protocol_num' in n:
            return r.choice([6, 17])
        return r.randint(1, 48)

    def floating(self, n):
        r = self.rnd
        city = r.choice(CITIES)
        if n == 'lat':
            return city[4]
        if n == 'long':
            return city[5]
        if 'score' in n:
            return round(r.uniform(2.0, 9.8), 1)
        if 'entropy' in n:
            return round(r.uniform(3.5, 7.9), 2)
        return round(r.uniform(0.1, 99.0), 2)

    def text(self, ent, n, spec, i, data):
        r, caption = self.rnd, registry.entity(ent)['caption']
        first, last = self.person(i)
        city = CITIES[i % len(CITIES)]
        exact = {
            'full_name': f'{first} {last}', 'given_name': first, 'surname': last, 'display_name': f'{first} {last}',
            'domain': DOMAIN, 'dkim_domain': DOMAIN, 'department': DEPARTMENTS[i % len(DEPARTMENTS)],
            'job_title': TITLES[i % len(TITLES)], 'company_name': 'Kestrel-Voss Ltd', 'vendor_name': r.choice(['Lenovo', 'Dell', 'Microsoft', 'Canonical']),
            'office_location': f'{city[0]}, floor {r.randint(2, 9)}', 'cost_center': f'CC-{r.randint(1000, 9999)}',
            'city': city[0], 'country': city[1], 'continent': city[2], 'postal_code': city[3],
            'region': r.choice(['eu-north-1', 'eu-west-1', 'us-east-1']), 'zone': r.choice(['eu-north-1a', 'us-east-1b']),
            'cmd_line': r.choice(COMMANDS), 'command': r.choice(COMMANDS).split(' ')[0], 'user_agent': r.choice(USER_AGENTS),
            'lang': 'en', 'encoding': 'utf-8', 'mime_type': r.choice(['application/pdf', 'application/json', 'text/plain']),
            'content_type': 'application/json', 'protocol_name': r.choice(['tcp', 'udp']), 'app_protocol_name': r.choice(['https', 'dns', 'smb']),
            'cipher': 'TLS_AES_256_GCM_SHA384', 'algorithm': r.choice(['SHA-256', 'RSA-2048', 'ECDSA-P256']),
            'architecture': 'x86_64', 'cpu_architecture': 'x86_64', 'sni': f'sso.{DOMAIN}', 'subdomain': 'sso',
            'isp': 'Telenor Norge', 'isp_org': 'Telenor ASA', 'registrar': 'Gandi SAS', 'phone_number': f'+47 2{r.randint(1000000, 9999999)}',
            'serial_number': f'SN{r.randint(10**8, 10**9 - 1)}', 'model': r.choice(['ThinkPad T14 Gen 5', 'OptiPlex 7020', 'PowerEdge R660']),
            'json_path': '$.user.name', 'ext': r.choice(['.exe', '.pdf', '.ps1']), 'ssid': 'KV-Corp', 'udid': self.uuid().upper(),
            'imei_list': f'35{r.randint(10**12, 10**13 - 1)}', 'iccid': f'8947{r.randint(10**14, 10**15 - 1)}',
            'ldap_dn': f'CN={first} {last},OU=Staff,DC=kv,DC=example', 'ldap_cn': f'{first} {last}',
            'issuer': 'CN=KV Issuing CA 2, O=Kestrel-Voss Ltd', 'subject': f'CN={r.choice(["vpn-gw", "sso", "files"])}.{DOMAIN}',
            'query_string': 'q=payroll&page=2', 'referrer': f'https://portal.{DOMAIN}/', 'working_directory': 'C:\\Windows\\System32',
            'severity': r.choice(['Low', 'Medium', 'High']), 'risk_level': r.choice(['Low', 'Medium', 'High']),
            'confidence': r.choice(['Low', 'Medium', 'High']), 'verdict': r.choice(['Benign', 'Suspicious']),
            'logon_type': r.choice(['Interactive', 'Network', 'RemoteInteractive']), 'auth_protocol': r.choice(['Kerberos', 'NTLM', 'SAML']),
            'kernel_release': '6.8.0-49-generic', 'hypervisor': 'KVM', 'log_name': r.choice(['Security', 'auth-gateway', 'netflow-collector']),
            'log_provider': 'Microsoft-Windows-Security-Auditing', 'log_level': r.choice(['info', 'warning']),
            'uid': None, 'tenant_uid': self.uuid(), 'vector_string': 'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H',
            'purl': f'pkg:pypi/requests@2.32.{r.randint(0, 3)}', 'cpe_name': 'cpe:2.3:a:openssl:openssl:3.0.13:*:*:*:*:*:*:*',
            'state': r.choice(['running', 'stopped']),
            'status_code': r.choice(['0x0', '0xC000006A', '200', '403', 'ERR_TIMEOUT']),
            'status_detail': r.choice(['Completed normally', 'Access denied by policy', 'Credentials expired',
                                       'Retried after transient network error']), 'status': r.choice(['Active', 'Resolved']),
        }
        if n in exact and exact[n] is not None:
            return exact[n]
        # Keyword rules (substring of the attribute name).
        if n == 'name' or n == 'title':
            hints = NAME_HINTS.get(ent)
            return hints[i % len(hints)] if hints else f'{CODENAMES[i % len(CODENAMES)]} {caption}'
        if n.endswith('uid') or n.endswith('_id') or n == 'eid':
            return f'{_slug(ent)[:12]}-{self.hexstr(10)}'
        if 'version' in n or n.endswith('_ver') or n in ('build', 'release', 'edition'):
            return f'{r.randint(1, 15)}.{r.randint(0, 9)}.{r.randint(0, 30)}'
        ent_spec = registry.entity(ent)
        if n == 'message' and ent_spec['kind'] == 'event':
            act = ent_spec['fields'].get('activity_id', {}).get('enum', {}).get(str(data.get('activity_id')), {})
            host = f'{r.choice(["ws-ada-17", "adm-jonah", "bkp-node-01", "lt-samira"])}.{DOMAIN}'
            return f'{caption}: {act.get("caption", "event")} on {host}'
        if 'message' in n or 'desc' in n or n in ('comment', 'summary', 'details', 'response_text', 'reason'):
            return _sentence(caption)
        if 'email' in n or 'mailbox' in n:
            return f'{self.username(i)}@{DOMAIN}'
        if 'path' in n or 'folder' in n or 'directory' in n:
            return FILES[i % len(FILES)][1]
        if 'hostname' in n or 'server' in n:
            return f'srv-{_slug(caption)[:10]}-{i + 1:02d}.{DOMAIN}'
        if n.endswith('name'):
            return f'{_slug(CODENAMES[i % len(CODENAMES)])}-{_slug(caption)[:24]}'
        if n in ('labels', 'label', 'tags', 'categories', 'category', 'classification', 'classifications'):
            return r.choice(['production', 'pci-scope', 'internal', 'crown-jewel'])
        if spec['requirement'] in ('required', 'recommended'):
            return f'{CODENAMES[(i + 3) % len(CODENAMES)].lower()}-{_slug(spec["caption"])[:24]}'
        return None


def _fanout(ent):
    if ent is None:
        return 10**6
    return sum(1 for s in ent['fields'].values() if s['kind'] in ('object', 'object_array') and not s.get('deprecated'))


def plan(kind_filter=lambda e: e['kind'] != 'event', available=()):
    """Order Components so every *required* link points at an earlier type.

    Returns (ordered entity names, {name: reason} for types that cannot be built).
    ``available`` names types that already have entries (Components, when planning Logs).
    Ties go to types with fewer outgoing links, so simple parts (OS, location...)
    exist before the big composite ones (device, process...) that can link them.
    """
    ents = {e['name']: e for e in registry.entities() if kind_filter(e)}
    skipped, needs = {}, {}
    for name, ent in ents.items():
        req = set()
        for spec in ent['fields'].values():
            if spec.get('deprecated') or spec['kind'] not in ('object', 'object_array'):
                continue
            target = spec['family'].split(':', 1)[1]
            if spec['requirement'] == 'required' and target != name:
                req.add(target)
        # A "fill one of" group made only of links needs at least one of its targets to exist first.
        for group in (ent.get('constraints') or {}).values():
            specs = [ent['fields'][n] for n in group if n in ent['fields'] and not ent['fields'][n].get('deprecated')]
            if specs and all(s['kind'] in ('object', 'object_array') for s in specs):
                targets = sorted({s['family'].split(':', 1)[1] for s in specs} - {name})
                if targets:
                    req.add(min(targets, key=lambda t: (_fanout(ents.get(t)), t)))
        needs[name] = req
    # Types that need something unknown or deprecated can never be built.
    changed = True
    while changed:
        changed = False
        for name, req in needs.items():
            if name in skipped:
                continue
            bad = [t for t in req if t not in available and (t not in ents or t in skipped)]
            if bad:
                skipped[name] = f'needs {bad[0]}, which cannot be created'
                changed = True
    fanout = {n: _fanout(ents[n]) for n in ents}
    pending = {n: set(r) - set(available) for n, r in needs.items() if n not in skipped}
    heap = [(fanout[n], n) for n, r in pending.items() if not r]
    heapq.heapify(heap)
    order = []
    while heap:
        _, n = heapq.heappop(heap)
        order.append(n)
        for m, r in pending.items():
            if n in r:
                r.discard(n)
                if not r and m not in order and all(m != h[1] for h in heap):
                    heapq.heappush(heap, (fanout[m], m))
    for n in pending:
        if n not in order:
            skipped[n] = 'its required links form a loop'
    return order, skipped


def build(factory, ent_name, i, pool, *, optional_links=0.6, optional_values=0.5):
    """One entry's data (OCSF attribute -> value), links given as ids of earlier entries.

    ``pool`` maps entity name -> ids that may be linked. Required and recommended
    fields are always filled when possible; optional ones some of the time.
    Returns None plus a reason when a required field cannot be filled.
    """
    r = factory.rnd
    ent = registry.entity(ent_name)
    fields = {n: s for n, s in ent['fields'].items() if not s.get('deprecated')}
    siblings = {s['sibling'] for s in fields.values() if s['kind'] == 'enum' and s.get('sibling')}
    cons = ent.get('constraints') or {}
    just_one = [n for n in cons.get('just_one', []) if n in fields]
    data = {}

    def fill(name, spec, force=False):
        if spec['kind'] in ('object', 'object_array'):
            target = spec['family'].split(':', 1)[1]
            ids = pool.get(target) or []
            if not ids:
                return False
            if spec['kind'] == 'object':
                data[name] = r.choice(ids)
            else:
                data[name] = r.sample(ids, min(len(ids), r.randint(1, 2)))
            return True
        value = factory.value(ent_name, name, spec, i, data)
        if value is None and force and spec['kind'] in ('primitive', 'primitive_array'):
            value = factory.text(ent_name, name.lower(), {**spec, 'requirement': 'required'}, i, data) \
                if spec.get('base_type') == 'string_t' else None
            if spec['kind'] == 'primitive_array' and value is not None:
                value = [value]
        if value is None:
            return False
        data[name] = value
        return True

    # Enums first, so values that depend on them (a hash length, a sibling caption) can read them.
    ordered = sorted(fields.items(), key=lambda kv: (kv[1]['kind'] != 'enum', kv[0]))
    for name, spec in ordered:
        if name in registry.DERIVED_FIELDS or name in siblings or name in just_one:
            continue
        req = spec['requirement']
        is_link = spec['kind'] in ('object', 'object_array')
        if req == 'required':
            if not fill(name, spec, force=True):
                return None, f'could not fill required field "{name}"'
        elif req == 'recommended':
            fill(name, spec)
        elif r.random() < (optional_links if is_link else optional_values):
            fill(name, spec)
    if just_one:  # fill exactly one member, picked at random
        for n in r.sample(just_one, len(just_one)):
            if fill(n, fields[n], force=True):
                break
        else:
            return None, 'could not fill any field of its "exactly one of" group'
    for group in [cons.get('at_least_one', [])]:
        group = [n for n in group if n in fields]
        if group and all(validation.is_empty(data.get(n)) for n in group):
            if not any(fill(n, fields[n], force=True) for n in r.sample(group, len(group))):
                return None, 'could not fill any field of its "at least one of" group'
    return data, None
