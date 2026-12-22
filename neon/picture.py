"""How the map draws each OCSF type: which question it answers (its place in the picture) and its icon.

Who is always on the left, where on the right, what at the top and proof at the bottom. This is a
drawing aid, not part of OCSF, so it lives here and not in the schema code. First match wins.
"""
import re

RULES = [(zone, icon, re.compile(pattern)) for zone, icon, pattern in (
    ('what', 'mail', r'email|message'),
    ('what', 'file', r'file|folder|clipboard|databucket|image|long_string|script|document|kb_article'),
    ('proof', 'print', r'fingerprint|hash|digital_signature'),
    ('proof', 'cert', r'certificate|tls|^san$|sbom|encryption|attestation'),
    ('who', 'clock', r'session'),
    ('where', 'globe', r'network_endpoint|network_proxy'),
    ('who', 'key', r'authenticat|authorize|credential|token|auth_factor|privilege|permission|access|iam_role|authorization|delegation|scim|sso|^idp$'),
    ('who', 'people', r'group|organization|entity_management|managed_entity'),
    ('who', 'robot', r'^ai_|agent|autonomous'),
    ('who', 'admin', r'user|actor|account|person|contact|identity|threat_actor|campaign|osint'),
    ('proof', 'tag', r'metadata|product|logger|reporter|extension|transformation|classifier|vendor|trait|key_value|feature'),
    ('proof', 'eye', r'observ|enrichment|evidence|sensor|trace|span|reputation|anomal|baseline|graph|node|edge|metric'),
    ('what', 'bug', r'vulnerab|cve|cvss|cwe|epss|malware|attack|tactic|technique|kill_chain|finding|advisory|affected|d3f|mitigation|threat'),
    ('proof', 'shield', r'cis_|compliance|assessment|check|policy|rule|remediation|security|scan|analytic|analysis|incident'),
    ('where', 'cloud', r'cloud|container|web_resource'),
    ('where', 'pin', r'location|site|area|whois'),
    ('where', 'chip', r'hw_info|cpu|gpu|display|keyboard|peripheral|kernel|memory|^os$|operating'),
    ('where', 'plane', r'aircraft|aerial|drone|unmanned|airborne'),
    ('where', 'laptop', r'device|endpoint|patch_state|config_state|startup'),
    ('where', 'globe', r'network|url|dns|domain|port|wifi|proxy|balancer|interface|dhcp|ntp|tunnel|packet|connection'),
    ('what', 'swap', r'http|request|response|api|rpc|rdp|ssh|smb|ftp'),
    ('what', 'db', r'database|datastore|table|query|data_'),
    ('what', 'clock', r'timespan|occurrence|time'),
    ('what', 'component', r'package|software|module|application|component'),
    ('what', 'gear', r'process|service|job|function|environment|parameter|activity|event|ticket'),
)]
LIMIT, PER_PLACE, ENOUGH = 8, 3, 6
GENERIC = ('observables', 'enrichments')      # on every Log, so they say little about any one of them


def look(name):
    return next(((zone, icon) for zone, icon, rx in RULES if rx.search(name)), ('what', 'component'))


def choose(links):
    """The few links worth drawing: every required one, then recommended, and optional ones only to fill up."""
    def rank(link):
        level = {'required': 0, 'recommended': 1}.get(link['requirement'], 2)
        return (3 if link['field'] in GENERIC else level, not link['primary'])
    chosen, used = set(), {}
    for link in sorted(links, key=rank):
        required = link['requirement'] == 'required'
        full = len(chosen) >= (LIMIT if rank(link)[0] < 2 else ENOUGH) or used.get(link['zone'], 0) >= PER_PLACE
        if required or not full:
            chosen.add(link['field'])
            used[link['zone']] = used.get(link['zone'], 0) + 1
    # A type whose parts all answer the same question is drawn as a ring, so the limit per place does not apply.
    if len(used) == 1:
        chosen.update(l['field'] for l in sorted(links, key=rank)[:ENOUGH] if l['zone'] in used)
    return chosen
