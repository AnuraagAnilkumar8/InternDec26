"""The front page's sample logs: four native formats and how each value maps into OCSF.

These are made-up samples (documentation IP ranges, invented names), and the page says so.
In ``raw``, ``«path|text»`` marks a value and the OCSF field(s) it fills. Everything shown about
the OCSF side (captions, enum labels, class and category) is read from the real schema.
"""
import re
from datetime import datetime, timezone
from functools import lru_cache

from ocsf import registry

MARK = re.compile(r'«([^|»]+)\|([^»]+)»')


def _ms(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp() * 1000)


# fields: (OCSF path, stored value, what the source calls it)
SAMPLES = [
    {
        'key': 'windows', 'name': 'Windows sign-in', 'format': 'Event log, XML', 'entity': 'authentication',
        'message': 'Sample: ada.l signed in to FIN-WS-07 over Remote Desktop',
        'product': {'name': 'Windows Security Log', 'vendor_name': 'Microsoft'},
        'raw': '''<Event>
  <System>
    <EventID>«activity_id,status_id|4624»</EventID>
    <TimeCreated SystemTime="«time|2026-12-22T09:15:31Z»"/>
    <Computer>«dst_endpoint.hostname|FIN-WS-07»</Computer>
  </System>
  <EventData>
    <Data Name="TargetUserSid">«user.uid|S-1-5-21-4096-1108»</Data>
    <Data Name="TargetUserName">«user.name|ada.l»</Data>
    <Data Name="LogonType">«logon_type_id|10»</Data>
    <Data Name="IpAddress">«src_endpoint.ip|203.0.113.24»</Data>
    <Data Name="IpPort">«src_endpoint.port|53120»</Data>
  </EventData>
</Event>''',
        'fields': [
            ('activity_id', 1, 'EventID'), ('status_id', 1, 'EventID'), ('time', _ms('2026-12-22T09:15:31'), 'SystemTime'),
            ('user.name', 'ada.l', 'TargetUserName'), ('user.uid', 'S-1-5-21-4096-1108', 'TargetUserSid'),
            ('src_endpoint.ip', '203.0.113.24', 'IpAddress'), ('src_endpoint.port', 53120, 'IpPort'),
            ('dst_endpoint.hostname', 'FIN-WS-07', 'Computer'), ('logon_type_id', 10, 'LogonType'),
        ],
    },
    {
        'key': 'ssh', 'name': 'Linux SSH', 'format': 'Auth log, plain text', 'entity': 'authentication',
        'message': 'Sample: ada.l failed to sign in to web-01 over SSH',
        'product': {'name': 'OpenSSH', 'vendor_name': 'OpenBSD'},
        'raw': '«time|Dec 22 09:14:07» «dst_endpoint.hostname|web-01» «service.name|sshd»[2417]: '
               '«activity_id,status_id|Failed password» for «user.name|ada.l» from «src_endpoint.ip|203.0.113.24» '
               'port «src_endpoint.port|52814» ssh2',
        'fields': [
            ('activity_id', 1, '“password”'), ('status_id', 2, '“Failed”'),
            ('time', _ms('2026-12-22T09:14:07'), 'start of line, year added'),
            ('user.name', 'ada.l', 'word after “for”'),
            ('src_endpoint.ip', '203.0.113.24', 'word after “from”'), ('src_endpoint.port', 52814, 'word after “port”'),
            ('dst_endpoint.hostname', 'web-01', 'word after the time'), ('service.name', 'sshd', 'process name'),
        ],
    },
    {
        'key': 'firewall', 'name': 'Firewall', 'format': 'Connection log, key=value', 'entity': 'network_activity',
        'message': 'Sample: firewall allowed 203.0.113.24 to reach 198.51.100.10 on port 22',
        'product': {'name': 'Edge firewall', 'vendor_name': 'Example'},
        'raw': 'ts=«time|2026-12-22T09:14:02Z» dev=fw-edge-01 action=«activity_id,status_id|accept» '
               'dir=«connection_info.direction_id|in» proto=«connection_info.protocol_name|tcp» '
               'src=«src_endpoint.ip|203.0.113.24» sport=«src_endpoint.port|52814» '
               'dst=«dst_endpoint.ip|198.51.100.10» dport=«dst_endpoint.port|22» '
               'sent=«traffic.bytes_out|4182» rcvd=«traffic.bytes_in|3977»',
        'fields': [
            ('activity_id', 1, 'action'), ('status_id', 1, 'action'), ('time', _ms('2026-12-22T09:14:02'), 'ts'),
            ('src_endpoint.ip', '203.0.113.24', 'src'), ('src_endpoint.port', 52814, 'sport'),
            ('dst_endpoint.ip', '198.51.100.10', 'dst'), ('dst_endpoint.port', 22, 'dport'),
            ('connection_info.direction_id', 1, 'dir'), ('connection_info.protocol_name', 'tcp', 'proto'),
            ('traffic.bytes_out', 4182, 'sent'), ('traffic.bytes_in', 3977, 'rcvd'),
        ],
    },
    {
        'key': 'cloud', 'name': 'Cloud sign-in', 'format': 'Audit event, JSON', 'entity': 'authentication',
        'message': 'Sample: ada.l signed in to the cloud console',
        'product': {'name': 'Cloud audit trail', 'vendor_name': 'Example'},
        'raw': '''{
  "eventTime": "«time|2026-12-22T09:16:48Z»",
  "eventSource": "«service.name|signin.cloud.example»",
  "eventName": "«activity_id|ConsoleLogin»",
  "userIdentity": {
    "principalId": "«user.uid|EXAMPLE7Q2»",
    "userName": "«user.name|ada.l»"
  },
  "sourceIPAddress": "«src_endpoint.ip|203.0.113.24»",
  "additionalEventData": { "MFAUsed": "«is_mfa|No»" },
  "responseElements": { "ConsoleLogin": "«status_id|Success»" }
}''',
        'fields': [
            ('activity_id', 1, 'eventName'), ('status_id', 1, 'ConsoleLogin result'),
            ('time', _ms('2026-12-22T09:16:48'), 'eventTime'),
            ('user.name', 'ada.l', 'userIdentity.userName'), ('user.uid', 'EXAMPLE7Q2', 'userIdentity.principalId'),
            ('src_endpoint.ip', '203.0.113.24', 'sourceIPAddress'), ('service.name', 'signin.cloud.example', 'eventSource'),
            ('is_mfa', False, 'MFAUsed'),
        ],
    },
]

GROUPS = [('What happened', ('activity_id', 'status_id', 'time')), ('Who', ('user',)), ('From', ('src_endpoint',)),
          ('To', ('dst_endpoint', 'service')), ('Details', ('logon_type_id', 'is_mfa', 'connection_info', 'traffic'))]

# The side-by-side table: plain question, then the OCSF field(s) that answer it.
SHAPE = [('What happened?', ('activity_id',)), ('Did it work?', ('status_id',)), ('Who?', ('user.name',)),
         ('From where?', ('src_endpoint.ip',)), ('To where?', ('dst_endpoint.hostname', 'dst_endpoint.ip')), ('When?', ('time',))]

QUESTIONS = [
    {'key': 'ip', 'label': 'What came from 203.0.113.24?', 'query': "src_endpoint.ip = '203.0.113.24'", 'path': 'src_endpoint.ip', 'value': '203.0.113.24'},
    {'key': 'user', 'label': 'What did ada.l do?', 'query': "user.name = 'ada.l'", 'path': 'user.name', 'value': 'ada.l'},
    {'key': 'failed', 'label': 'What failed?', 'query': 'status_id = 2', 'path': 'status_id', 'value': 2},
]


# What the front page offers to try: the same logs as plain text, plus one from a web server.
TRY = [{'key': key, 'label': label, 'raw': MARK.sub(r'\2', next(s['raw'] for s in SAMPLES if s['key'] == key))}
       for key, label in (('ssh', 'Linux server'), ('firewall', 'Firewall'), ('windows', 'Windows PC'), ('cloud', 'Cloud account'))] + [
    {'key': 'web', 'label': 'Web server', 'raw': '203.0.113.24 - ada.l [22/Dec/2026:09:18:20 +0000] "GET /reports/q4.pdf HTTP/1.1" 200 48213 '
                                                 '"-" "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"'}]


def spec_for(entity, path):
    """Follow a dotted path through the schema; returns the last field's spec (KeyError if it isn't real)."""
    *links, last = path.split('.')
    ent = registry.entity(entity)
    for name in links:
        ent = registry.entity(ent['fields'][name]['family'].split(':', 1)[1])
    return ent['fields'][last]


def _shown(spec, value):
    if spec['kind'] == 'enum':
        return spec['enum'][str(value)]['caption']
    if spec['type'] == 'timestamp_t':
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    return {True: 'Yes', False: 'No'}.get(value, str(value)) if isinstance(value, bool) else str(value)


def _segments(raw):
    out, pos = [], 0
    for m in MARK.finditer(raw):
        out += [{'t': raw[pos:m.start()], 'p': []}, {'t': m[2], 'p': m[1].split(',')}]
        pos = m.end()
    return [s for s in out + [{'t': raw[pos:], 'p': []}] if s['t']]


def record(sample):
    """The full OCSF record for a sample, as nested JSON (class ids are left for the app to derive)."""
    out = {'severity_id': 1, 'message': sample['message'], 'raw_data': MARK.sub(r'\2', sample['raw']),
           'metadata': {'version': registry.info().get('ocsf_version'), 'product': sample['product']}}
    for path, value, _source in sample['fields']:
        *links, last = path.split('.')
        node = out
        for name in links:
            node = node.setdefault(name, {})
        node[last] = value
    return out


@lru_cache(maxsize=1)
def page_data():
    cats = registry.info()['categories']
    samples = []
    for s in SAMPLES:
        ent = registry.entity(s['entity'])
        rows = {}
        for path, value, source in s['fields']:
            spec = spec_for(s['entity'], path)
            rows[path] = {'path': path, 'caption': spec['caption'], 'shown': _shown(spec, value), 'value': value,
                          'coded': spec['kind'] == 'enum', 'from': source}
        groups = [{'title': title, 'rows': [r for p, r in rows.items() if p.split('.')[0] in heads]} for title, heads in GROUPS]
        samples.append({'key': s['key'], 'name': s['name'], 'format': s['format'], 'entity': s['entity'],
                        'class': ent['caption'], 'category': cats[ent['category']]['caption'],
                        'segments': _segments(s['raw']), 'snippet': MARK.sub(r'\2', s['raw'])[:170],
                        'groups': [g for g in groups if g['rows']], 'record': record(s), '_rows': rows})
    shape = [{'question': q, 'paths': paths, 'path': paths[0] if len(paths) == 1 else paths[0].split('.')[0],
              'cells': [{'key': s['key'], 'source': s['name'], **next((s['_rows'][p] for p in paths if p in s['_rows']), {})} for s in samples]}
             for q, paths in SHAPE]
    questions = [{**q, 'hits': [s['key'] for s in samples if q['path'] in s['_rows'] and s['_rows'][q['path']]['value'] == q['value']],
                  'names': [{'source': s['name'], 'name': s['_rows'][q['path']]['from'] if q['path'] in s['_rows'] else None} for s in samples]}
                 for q in QUESTIONS]
    return {'samples': [{k: v for k, v in s.items() if k != '_rows'} for s in samples], 'shape': shape, 'questions': questions}
