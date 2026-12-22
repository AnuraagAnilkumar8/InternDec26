"""Reads a pasted log and says where each value belongs in OCSF. Used by the front page.

Three steps:
  1. find()    cut the text into named values (JSON, XML, key=value, CEF, web server or syslog text)
  2. ALIASES   what each tool calls a thing -> one role ("src", "IpAddress", "rhost" -> src_ip)
  3. PATHS     that role -> the first OCSF field that exists on the chosen event type
Every path is looked up in the real schema and every value is checked by the real validator. What it
cannot place is handed back as "left", for a person to place. It never guesses silently.
"""
import json
import re
from datetime import datetime, timezone

from ocsf import records, registry, validation

from . import picture

MAX_LENGTH = 10_000
EMPTY = {'', '-', 'null', 'none', 'n/a', '(null)'}

# What different tools call the same thing. The first names are the ones shown as examples.
ALIASES = {role: names.split() for role, names in {
    'time': 'eventTime ts SystemTime @timestamp timestamp time rt datetime event_time start',
    'user': 'TargetUserName userName suser user username usr acct account login duser user_name',
    'user_uid': 'TargetUserSid principalId user_id userid suid',
    'user_domain': 'TargetDomainName user_domain',
    'actor_user': 'SubjectUserName', 'actor_uid': 'SubjectUserSid', 'actor_domain': 'SubjectDomainName',
    'src_ip': 'sourceIPAddress IpAddress src srcip rhost src_ip source_ip client_ip clientip remote_addr remote_ip saddr ip id.orig_h',
    'src_port': 'sport IpPort spt srcport src_port source_port id.orig_p',
    'src_host': 'WorkstationName shost src_host',
    'dst_ip': 'dst dstip dest_ip dst_ip destination_ip daddr server_ip id.resp_h',
    'dst_port': 'dport dpt dstport dst_port dest_port destination_port id.resp_p',
    'dst_host': 'dhost dst_host dest_host vhost',
    'host': 'Computer hostname host computername computer_name',
    'service': 'eventSource service app program svc',
    'proto': 'proto protocol transport', 'direction': 'dir direction',
    'bytes_out': 'sent bytes_out bytes_sent sentbyte orig_bytes', 'bytes_in': 'rcvd bytes_in bytes_received rcvdbyte resp_bytes',
    'code': 'EventID EventCode event_id', 'action': 'action act eventName event event_type event_name', 'result': 'result status outcome ConsoleLogin',
    'severity': 'severity level sev', 'message': 'msg message', 'reason': 'reason FailureReason errorMessage',
    'method': 'method http_method request_method', 'url': 'url uri request_uri path request', 'http_code': 'status_code sc_status response_code http_status',
    'agent': 'user_agent userAgent http_user_agent', 'query': 'query qname QueryName rrname', 'query_type': 'qtype query_type qtype_name rrtype',
    'process': 'NewProcessName Image process_name exe', 'pid': 'NewProcessId pid process_id', 'command': 'CommandLine cmdline command command_line',
    'mfa': 'MFAUsed mfa is_mfa', 'logon_type': 'LogonType logon_type',
}.items()}
PATHS = {
    'time': ['time'], 'user': ['user.name', 'actor.user.name'], 'user_uid': ['user.uid', 'actor.user.uid'], 'user_domain': ['user.domain', 'actor.user.domain'],
    'actor_user': ['actor.user.name'], 'actor_uid': ['actor.user.uid'], 'actor_domain': ['actor.user.domain'],
    'src_ip': ['src_endpoint.ip', 'device.ip'], 'src_port': ['src_endpoint.port'], 'src_host': ['src_endpoint.hostname'],
    'dst_ip': ['dst_endpoint.ip'], 'dst_port': ['dst_endpoint.port'], 'dst_host': ['dst_endpoint.hostname'],
    'host': ['device.hostname'], 'service': ['service.name'],
    'proto': ['connection_info.protocol_name'], 'direction': ['connection_info.direction_id'],
    'bytes_out': ['traffic.bytes_out'], 'bytes_in': ['traffic.bytes_in'],
    'severity': ['severity_id'], 'message': ['message'], 'reason': ['status_detail'],
    'method': ['http_request.http_method'], 'url': ['http_request.url.path', 'url.path'], 'http_code': ['http_response.code', 'status_code'],
    'length': ['http_response.length'], 'agent': ['http_request.user_agent'], 'query': ['query.hostname'], 'query_type': ['query.type'],
    'process': ['process.name'], 'pid': ['process.pid'], 'command': ['process.cmd_line'],
    'mfa': ['is_mfa'], 'logon_type': ['logon_type_id'],
}
_flat = lambda name: re.sub(r'[^a-z0-9]', '', name.lower())  # noqa: E731
ROLE = {_flat(name): role for role, names in ALIASES.items() for name in names}

# Windows event codes: event type, activity, result
WINDOWS = {'4624': ('authentication', 1, 1), '4625': ('authentication', 1, 2), '4634': ('authentication', 2, 1), '4647': ('authentication', 2, 1),
           '4768': ('authentication', 3, None), '4769': ('authentication', 4, None), '4688': ('process_activity', 1, 1), '4689': ('process_activity', 2, 1)}
METHODS = 'GET POST PUT DELETE HEAD OPTIONS PATCH CONNECT TRACE'.split()
BAD = re.compile(r'fail|invalid|den(?:y|ied)|block|drop|reject|refus|wrong|incorrect|error|unsuccess', re.I)
GOOD = re.compile(r'accept|success|allow|permit|pass(?!word)|opened|granted|succeeded|logged|signed|^ok$|^built', re.I)
SIGN_IN = re.compile(r'log(?:ged|s)?[ _-]?(?:in|on|off|out)\b|console ?login|sign(?:ed)?[ _-]?(?:in|out)|(?:failed|accepted) (?:password|publickey)|'
                     r'authenticat|session (?:opened|closed)|invalid user', re.I)
SIGN_OUT = re.compile(r'log(?:ged)?[ _-]?(?:off|out)|sign(?:ed)?[ _-]?out|session closed', re.I)
CLOSED = re.compile(r'clos|teardown|\bend\b|finish', re.I)
WORDS = {
    'direction_id': {'in': 1, 'inbound': 1, 'ingress': 1, 'out': 2, 'outbound': 2, 'egress': 2},
    'severity_id': {'debug': 1, 'info': 1, 'informational': 1, 'notice': 1, 'low': 2, 'warn': 3, 'warning': 3, 'medium': 3, 'error': 4, 'err': 4,
                    'high': 4, 'critical': 5, 'crit': 5, 'alert': 5, 'fatal': 6, 'emergency': 6},
}

IPV4 = r'(?:\d{1,3}\.){3}\d{1,3}'
KV = re.compile(r'''(?<![\w.@-])([A-Za-z_@][\w.@-]*)=("(?:[^"\\]|\\.)*"|'[^']*'|[^\s,;|"')]+)''')
CEF_KV = re.compile(r'(?<![\w.-])([A-Za-z_][\w.-]*)=')
XML_TEXT = re.compile(r'<([A-Za-z][\w:.-]*)([^<>]*)>([^<>]+)</')
XML_ATTR = re.compile(r'''([A-Za-z][\w:.-]*)\s*=\s*(["'])([^"'<>]*)\2''')
JSON_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null|[{}\[\],:]')
WEB = re.compile(r'(?<![0-9A-Fa-f.:])(?P<src_ip>[0-9A-Fa-f.:]+) \S+ (?P<user>\S+) \[(?P<time>[^\]\n]+)\] "(?P<method>[A-Z]+) (?P<url>[^\s"]+)(?: HTTP/[\d.]+)?" '
                 r'(?P<http_code>\d{3}) (?P<length>\d+|-)(?: "[^"\n]*" "(?P<agent>[^"\n]*)")?')
SYSLOG = re.compile(r'(?:<\d+>)?(?:1 )?(?P<time>[A-Z][a-z]{2} +\d+ \d\d:\d\d:\d\d|\d{4}-\d\d-\d\dT[\d:.]+(?:Z|[+-]\d\d:?\d\d)?) (?P<host>[\w.-]+) (?P<service>[\w./-]+?)(?:\[\d+\]| \d+ \S+)?:? ')
ACTION = re.compile(r'\b(?:(?:failed|accepted) \w+|session (?:opened|closed)|invalid user|authentication failure|(?:logged|signed) (?:in|out|on|off)|'
                    r'login (?:failed|succeeded)|failed login|denied|blocked|dropped|allowed|permitted|refused)\b', re.I)
TEXT = [
    ('action', ACTION),
    ('user', re.compile(r'''\b(?:for|by|user)(?: invalid)?(?: user)?[ :]+["']?(?!user\b|invalid\b|from\b|by\b)([A-Za-z][\w.@\\$-]*)''', re.I)),
    ('src_ip', re.compile(rf'\b(?:from|src|source|client)[ :]+({IPV4})', re.I)),
    ('dst_ip', re.compile(rf'\b(?:to|dst|destination)[ :]+({IPV4})', re.I)),
    ('src_port', re.compile(rf'\bfrom {IPV4}(?: port |:)(\d+)', re.I)),
    ('dst_port', re.compile(rf'\bto {IPV4}(?: port |:)(\d+)', re.I)),
]
ISO = re.compile(r'\b\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?')


# -- 1. cut the text into named values ---------------------------------------

def _json(raw):
    """Values of a JSON log with their exact place in the text. Works on text that is still being typed."""
    stack, key, last, out = [], None, None, []
    for m in JSON_TOKEN.finditer(raw):
        t = m[0]
        if t in '{[':
            stack.append((t, key))
            key = None
        elif t in '}]':
            if stack:
                stack.pop()
            key = last = None
        elif t == ':':
            key, last = last, None
        elif t == ',':
            key = None if stack and stack[-1][0] == '{' else key
        elif t[0] == '"' and re.match(r'\s*:', raw[m.end():m.end() + 20]) and stack and stack[-1][0] == '{':
            last = t[1:-1]
        elif key or (stack and stack[-1][0] == '['):
            quoted = t[0] == '"'
            names = [k for _, k in stack if k] + ([key] if key else [])
            out.append(('.'.join(names), m.start() + quoted, m.end() - quoted))
    return out


def _xml(raw):
    out = []
    for m in XML_TEXT.finditer(raw):
        named = re.search(r'''\bName\s*=\s*["']([^"']+)''', m[2])
        out.append((named[1] if named else m[1], m.start(3), m.end(3)))
    for tag in re.finditer(r'<[A-Za-z][^<>]*>', raw):
        out += [(a[1], tag.start() + a.start(3), tag.start() + a.end(3)) for a in XML_ATTR.finditer(tag[0])
                if a[1] != 'Name' and not a[1].startswith('xmlns')]
    return out


def _pairs(raw):
    return [(m[1], m.start(2) + (m[2][0] in '"\''), m.end(2) - (m[2][0] in '"\'')) for m in KV.finditer(raw)]


def _cef(raw):
    """CEF:0|vendor|product|version|id|name|severity|key=value key=value, where values may hold spaces."""
    start = raw.index('CEF:')
    parts, pos = [], start
    for piece in raw[start:].split('|', 7):
        parts.append((pos, pos + len(piece)))
        pos += len(piece) + 1
    if len(parts) < 8:
        return []
    out = [('action', *parts[5]), ('severity', *parts[6])]
    keys = list(CEF_KV.finditer(raw, parts[7][0]))
    for m, after in zip(keys, keys[1:] + [None]):
        end = after.start() if after else len(raw)
        out.append((m[1], m.end(), m.end() + len(raw[m.end():end].rstrip())))
    return out


def find(raw):
    """(format in plain words, [{key, role, start, end}])"""
    text, found = raw.lstrip(), []
    named = lambda items: [{'key': k, 'role': ROLE.get(_flat(k)) or ROLE.get(_flat(k.split('.')[-1])), 'start': a, 'end': b}  # noqa: E731
                           for k, a, b in items]
    groups = lambda m: [{'key': '', 'role': r, 'start': m.start(r), 'end': m.end(r)} for r in m.re.groupindex if m[r]]  # noqa: E731
    web = WEB.search(raw)
    if text[:1] in ('{', '['):
        return 'JSON', named(_json(raw))
    if text[:1] == '<' and re.match(r'<[?A-Za-z]', text):
        return 'XML', named(_xml(raw))
    if web:
        return 'a web server log', groups(web)
    kind = 'plain text'
    head = SYSLOG.match(raw)
    if head:
        kind, found = 'a syslog line', groups(head)
    if 'CEF:' in raw:
        return 'CEF', found + named(_cef(raw))
    pairs = _pairs(raw)
    if len(pairs) >= 3:
        kind = 'key=value'
    found += named(pairs)
    free = lambda a, b: all(b <= f['start'] or a >= f['end'] for f in found)  # noqa: E731
    have = lambda role: any(f['role'] == role for f in found)  # noqa: E731
    for role, rx in TEXT:
        m = None if have(role) else rx.search(raw, head.end() if head else 0)
        if m and free(*m.span(m.lastindex or 0)):
            found.append({'key': '', 'role': role, 'start': m.start(m.lastindex or 0), 'end': m.end(m.lastindex or 0)})
    when = None if have('time') else ISO.search(raw)
    if when and free(*when.span()):
        found.append({'key': '', 'role': 'time', 'start': when.start(), 'end': when.end()})
    for m in re.finditer(rf'(?<![\d.]){IPV4}(?![\d.])', raw):
        role = next((r for r in ('src_ip', 'dst_ip') if not have(r)), None)
        if role and free(*m.span()):
            found.append({'key': '', 'role': role, 'start': m.start(), 'end': m.end()})
    return kind, found


# -- 2. which event type, and what happened ----------------------------------

def detect(raw, found):
    has = {f['role'] for f in found}
    code = next((raw[f['start']:f['end']] for f in found if f['role'] == 'code'), '')
    if code in WINDOWS:
        return WINDOWS[code][0]
    if 'method' in has and any(f['role'] == 'method' and raw[f['start']:f['end']].upper() in METHODS for f in found):
        return 'http_activity'
    if 'query' in has:
        return 'dns_activity'
    if SIGN_IN.search(raw) and has & {'user', 'user_uid', 'src_ip'}:
        return 'authentication'
    if has & {'command', 'process'}:
        return 'process_activity'
    if {'src_ip', 'dst_ip'} <= has or ('proto' in has and has & {'src_ip', 'dst_ip'}):
        return 'network_activity'
    return ''


def _judge(entity, role, text):
    """Activity and result that a word such as "accept" or "Failed password" stands for."""
    if role == 'code':
        known = WINDOWS.get(text)
        return {'activity_id': known[1], 'status_id': known[2]} if known and known[0] == entity else {}
    out = {'status_id': 2 if BAD.search(text) else 1 if GOOD.search(text) else None}
    if role == 'result':
        return out
    if entity == 'authentication' and (SIGN_IN.search(text) or out['status_id']):
        out['activity_id'] = 2 if SIGN_OUT.search(text) else 1
    if entity == 'network_activity':
        out['activity_id'] = 2 if CLOSED.search(text) else {1: 1, 2: 5}.get(out['status_id'])
    return out


# -- 3. onto OCSF fields -----------------------------------------------------

def spec_at(entity, path):
    """The schema's entry for a dotted path, or None if this event type has no such field."""
    ent = registry.entity(entity)
    *links, last = path.split('.')
    for name in links:
        spec = ent['fields'].get(name) if ent else None
        if not spec or spec['kind'] != 'object' or spec.get('deprecated'):
            return None
        ent = registry.entity(spec['family'].split(':', 1)[1])
    spec = ent['fields'].get(last) if ent else None
    return spec if spec and spec['kind'] in ('primitive', 'enum') and not spec.get('deprecated') else None


def to_ms(text):
    """A time as OCSF stores it. Returns (milliseconds, note about anything assumed)."""
    text = text.strip()
    if re.fullmatch(r'\d{10}(\.\d+)?', text):
        return int(float(text) * 1000), ''
    if re.fullmatch(r'\d{13}', text):
        return int(text), ''
    try:
        when = datetime.fromisoformat(re.sub(r'(\.\d{6})\d+', r'\1', text))
        return (int(when.timestamp() * 1000), '') if when.tzinfo else (int(when.replace(tzinfo=timezone.utc).timestamp() * 1000), 'read as UTC')
    except ValueError:
        pass
    try:
        return int(datetime.strptime(text, '%d/%b/%Y:%H:%M:%S %z').timestamp() * 1000), ''
    except ValueError:
        pass
    now = datetime.now(timezone.utc)
    try:
        when = datetime.strptime(f'{now.year} {" ".join(text.split())}', '%Y %b %d %H:%M:%S').replace(tzinfo=timezone.utc)
    except ValueError:
        return None, ''
    if (when - now).days > 1:                     # a December line read in January
        when = when.replace(year=now.year - 1)
    return int(when.timestamp() * 1000), f'year {when.year} added, read as UTC'


def convert(spec, text):
    """(value in the type OCSF wants or None, note)"""
    text = text.strip()
    if spec['type'] == 'timestamp_t':
        return to_ms(text)
    if spec['kind'] == 'enum':
        value = WORDS.get(spec['ocsf'], {}).get(text.lower())
        if value is None and text in spec['enum']:
            value = int(text) if text.lstrip('-').isdigit() else text
        if value is None:
            value = next((int(k) for k, v in spec['enum'].items() if v['caption'].lower() == text.lower() and k.isdigit()), None)
        return value, ''
    if spec['base_type'] == 'boolean_t' or spec['type'] == 'boolean_t':
        return {'yes': True, 'true': True, '1': True, 'no': False, 'false': False, '0': False}.get(text.lower()), ''
    if spec['family'] in ('int', 'bigint') or spec['base_type'] in ('integer_t', 'long_t'):
        try:
            return int(text, 16 if text.lower().startswith('0x') else 10), ''
        except ValueError:
            return None, ''
    return text, ''


def shown(spec, value):
    if spec['kind'] == 'enum':
        return spec['enum'].get(str(value), {}).get('caption', str(value))
    if spec['type'] == 'timestamp_t':
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    return {True: 'Yes', False: 'No'}[value] if isinstance(value, bool) else str(value)


def _put(record, path, value):
    *links, last = path.split('.')
    for name in links:
        record = record.setdefault(name, {})
    record[last] = value


def _fill_unknown(entity, data):
    """OCSF has a code for "the log does not say": 0, Unknown. Use it where a code is required."""
    ent = registry.entity(entity)
    for name, spec in ent['fields'].items():
        if spec['kind'] == 'enum' and spec['requirement'] == 'required' and '0' in spec['enum'] and name not in data and not name.endswith('_uid'):
            data[name] = 0
        elif spec['kind'] == 'object' and isinstance(data.get(name), dict):
            _fill_unknown(spec['family'].split(':', 1)[1], data[name])


def _sentence(entity, get):
    who, src, dst = get('user.name') or get('actor.user.name'), get('src_endpoint.ip') or get('src_endpoint.hostname'), \
        get('dst_endpoint.hostname') or get('dst_endpoint.ip') or get('service.name') or get('device.hostname')
    failed, act, time = get('status_id') == 'Failure', get('activity_id'), get('time')
    at = f' at {time[11:19]}' if time else ''
    if entity == 'authentication':
        verb = 'signed out of' if act == 'Logoff' else 'failed to sign in to' if failed else 'signed in to' if get('status_id') else 'tried to sign in to'
        return f'{who or "Someone"} {verb} {dst or "a system"}{f" from {src}" if src else ""}{at}.'
    if entity == 'network_activity':
        verb = {'Open': 'connected to', 'Refuse': 'was refused by', 'Close': 'ended a connection to'}.get(act, 'sent traffic to')
        port = get('dst_endpoint.port')
        return f'{src or "Something"} {verb} {dst or "a system"}{f" on port {port}" if port else ""}{at}.'
    if entity == 'http_activity':
        code = get('http_response.code')
        return f'{src or "Something"} asked for {get("http_request.url.path") or "a page"}{f" and got {code}" if code else ""}{at}.'
    if entity == 'dns_activity':
        return f'{src or "Something"} looked up {get("query.hostname") or "a name"}{at}.'
    if entity == 'process_activity':
        verb = 'ended' if act == 'Terminate' else 'started'
        return f'{who or "Someone"} {verb} {get("process.name") or "a program"}{f" on {dst}" if dst else ""}{at}.'
    return ''


MAIN = ('name', 'hostname', 'ip', 'user.name', 'url.path', 'http_method', 'code', 'protocol_name', 'bytes_out', 'uid')


def _free(entity, prefix, taken):
    """Fields of one part that a leftover value could fill, most important first."""
    ent, out = registry.entity(entity), []
    rank = {'required': 0, 'recommended': 1}
    for spec in sorted(registry.ordered_fields(ent), key=lambda s: rank.get(s['requirement'], 2)):
        name = spec['ocsf']
        if spec.get('deprecated') or name.endswith('_uid') and prefix == '':
            continue
        if spec['kind'] == 'primitive':
            out.append({'path': prefix + name, 'caption': spec['caption']})
        elif spec['kind'] == 'object' and prefix and name in ('user', 'url', 'process', 'file'):
            inner = 'path' if name == 'url' else 'name'
            out.append({'path': f'{prefix}{name}.{inner}', 'caption': f'{spec["caption"]} {inner}'})
    return [f for f in out if f['path'] not in taken][:12]


def _parts(entity, rows):
    """The picture: the parts this log fills, then the main ones it leaves empty. Same places as on the map."""
    links = []
    for spec in registry.ordered_fields(registry.entity(entity)):
        if spec['kind'] == 'object' and not spec.get('deprecated'):
            zone, icon = picture.look(spec['family'].split(':', 1)[1])
            links.append({'field': spec['ocsf'], 'type': spec['family'].split(':', 1)[1], 'caption': spec['caption'], 'zone': zone, 'icon': icon,
                          'requirement': spec['requirement'], 'primary': spec.get('group') == 'primary'})
    usual, sides, out = picture.choose(links), {}, []
    room = {'who': 3, 'where': 3, 'what': 2, 'proof': 2}
    taken = {r['path'] for r in rows}
    for link in links:
        link['values'] = [r for r in rows if r['part'] == link['field']]
    for link in sorted((l for l in links if l['values'] or l['field'] in usual), key=lambda l: (not l['values'], l['requirement'] != 'required')):
        side = next((s for s in (link['zone'], 'what', 'proof', 'where', 'who') if sides.get(s, 0) < room[s]), None)
        if not side or (not link['values'] and len(out) >= 7):
            continue
        sides[side] = sides.get(side, 0) + 1
        tail = {r['path'].split('.', 1)[1]: r['shown'] for r in link['values']}
        main = next((tail[m] for m in MAIN if m in tail), next(iter(tail.values()), ''))
        if main and main == tail.get('bytes_out'):
            main += ' bytes'
        out.append({**link, 'side': side, 'main': main, 'free': _free(link['type'], link['field'] + '.', taken)})
    return out


def read(raw, entity='', place=(), drop=()):
    """Everything the front page shows for one pasted log."""
    kind, found = find(raw)
    detected = detect(raw, found)
    entity = entity or detected
    if not entity:
        return {'format': kind, 'entity': '', 'rows': [], 'parts': [], 'left': _left(raw, found, set()), 'problems': []}
    rows, used, problems = {}, set(), []

    def add(path, item, value, note='', by_hand=False):
        spec = spec_at(entity, path)
        if value is None or not spec or path in rows or (path in drop and not by_hand):
            return False
        issue = validation.check_scalar(spec, value, path)
        if issue:
            return False
        head = path.split('.')[0]
        role = item.get('role')
        rows[path] = {'path': path, 'part': head if '.' in path else 'self', 'caption': spec['caption'], 'value': value, 'shown': shown(spec, value),
                      'start': item['start'], 'end': item['end'], 'raw': raw[item['start']:item['end']], 'source': item.get('key', ''), 'note': note,
                      'also': [n for n in ALIASES.get(role, []) if _flat(n) != _flat(item.get('key', '').split('.')[-1])][:3]}
        used.add((item['start'], item['end']))
        return True

    for p in place:                                # what the person placed comes first
        spec, text = spec_at(entity, p['path']), raw[p['start']:p['end']]
        value, note = convert(spec, text) if spec else (None, '')
        item = next((f for f in found if (f['start'], f['end']) == (p['start'], p['end'])), {'key': '', 'role': None, 'start': p['start'], 'end': p['end']})
        if not add(p['path'], item, value, note, by_hand=True):
            problems.append(f'“{text[:60]}” does not fit {spec["caption"] if spec else p["path"]}.')
    by_hand = set(used)
    for f in found:
        span, role, text = (f['start'], f['end']), f['role'], raw[f['start']:f['end']]
        if span in by_hand or not role or text.strip().lower() in EMPTY:
            continue
        if role in ('code', 'action', 'result'):
            for path, value in _judge(entity, role, text).items():
                add(path, f, value)
            continue
        paths = PATHS.get(role, [])
        if role == 'host' and entity == 'authentication':
            paths = ['dst_endpoint.hostname']      # a sign-in log is written by the system signed in to
        elif role == 'proto' and text.isdigit():
            paths = ['connection_info.protocol_num']
        elif role == 'url':
            path, _, query = text.partition('?')
            if '://' in text:
                paths = ['http_request.url.url_string', 'url.url_string']
            elif query:
                cut = f['start'] + len(path)
                add('http_request.url.query_string', {**f, 'start': cut + 1}, query)
                f, text = {**f, 'end': cut}, path
                used.add(span)
        elif role in ('src_ip', 'dst_ip'):
            m = re.fullmatch(rf'(?:::ffff:)?({IPV4}):(\d+)', text)
            if m:                                  # "203.0.113.24:52814"
                add(role[:3] + '_endpoint.port', {**f, 'start': f['start'] + m.start(2)}, int(m[2]))
                f, text = {**f, 'end': f['start'] + m.end(1)}, m[1]
                used.add(span)
        elif role == 'process' and re.search(r'[\\/]', text):
            cut = re.search(r'[^\\/]*$', text).start()
            f, text = {**f, 'start': f['start'] + cut}, text[cut:]
            used.add(span)
        for path in paths:
            if path in drop:                       # taken out by hand: do not move it somewhere else
                break
            spec = spec_at(entity, path)
            value, note = convert(spec, text) if spec else (None, '')
            day = next((d for d in found if _flat(d['key']) == 'date'), None) if role == 'time' and value is None else None
            if day:                                # date=2026-12-22 time=09:14:02
                value, note = to_ms(f"{raw[day['start']:day['end']]}T{text}")
                note = f'joined with {day["key"]}, {note}'.rstrip(', ')
            if add(path, f, value, note):
                if day:
                    used.add((day['start'], day['end']))
                break
    get = lambda path: rows[path]['shown'] if path in rows else ''  # noqa: E731
    # Web logs say what happened through the method and the answer code.
    if entity == 'http_activity':
        method, code = rows.get('http_request.http_method'), rows.get('http_response.code')
        enum = spec_at(entity, 'activity_id')['enum']
        if method:
            add('activity_id', method, next((int(k) for k, v in enum.items() if v['caption'].lower() == method['value'].lower()), None))
        if code:
            add('status_id', code, 1 if code['value'] < 400 else 2)
    data = {}
    for path, row in rows.items():
        _put(data, path, row['value'])
    sentence = _sentence(entity, get)
    if sentence:
        data.setdefault('message', sentence)
    data['raw_data'] = raw
    data['metadata'] = {**data.get('metadata', {}), 'version': registry.info().get('ocsf_version')}
    data['metadata'].setdefault('product', {'name': get('service.name') or 'Pasted log'})
    _fill_unknown(entity, data)
    record, issues = records.check(entity, data)
    problems += [i['message'] for i in validation.errors(issues)]
    ent = registry.entity(entity)
    cats = registry.info()['categories']
    top = [r for r in rows.values() if r['part'] == 'self']
    return {
        'format': kind, 'entity': entity, 'detected': detected, 'label': ent['caption'], 'icon': picture.look(entity)[1],
        'category': cats[ent['category']]['caption'], 'sentence': sentence, 'rows': list(rows.values()), 'parts': _parts(entity, list(rows.values())),
        'self': {'values': top, 'free': _free(entity, '', set(rows))}, 'left': _left(raw, found, used), 'problems': problems, 'record': record,
    }


def _left(raw, found, used):
    covered = lambda f: any(a <= f['start'] and f['end'] <= b or f['start'] <= a and b <= f['end'] for a, b in used)  # noqa: E731
    return [{'key': f['key'], 'text': raw[f['start']:f['end']], 'start': f['start'], 'end': f['end']} for f in sorted(found, key=lambda f: f['start'])
            if raw[f['start']:f['end']].strip().lower() not in EMPTY and not covered(f)]
