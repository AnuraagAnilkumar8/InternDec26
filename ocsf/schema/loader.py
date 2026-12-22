"""
OCSF schema loader.

Reads the official OCSF schema folder (read-only) and produces one flat,
fully-resolved description of the event classes we care about plus every
object they reference (up to a depth limit).

Resolution rules, in the order they are applied:

1. ``$include`` -- an ``attributes`` block may pull in attributes from other
   files (usually profiles). Included attributes are tagged with the profile
   name; the including file's own attributes always win.
2. ``extends`` -- a class/object inherits every attribute of its parent; the
   child's definition of an attribute is merged *over* the parent's one
   (enums are merged key by key, everything else is overwritten).
3. Dictionary -- each attribute is finally merged over its global
   ``dictionary.json`` definition (which supplies type, caption, is_array...).
4. Profiles -- attributes that came from a profile are kept only if the
   profile is enabled (``profiles`` argument). Attributes a class re-declares
   with ``"profile": null`` are always kept.
"""
from __future__ import annotations

import copy
import json
import re
from collections import deque
from pathlib import Path

PRIMITIVE_BASE = {
    'boolean_t', 'float_t', 'integer_t', 'json_t', 'long_t', 'string_t',
}
REQUIREMENTS = ('required', 'recommended', 'optional')


class SchemaError(Exception):
    pass


def _read(path: Path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def _merge_attr(base: dict, over: dict) -> dict:
    """Merge one attribute definition over another (child wins, enums merge)."""
    out = copy.deepcopy(base)
    for key, value in over.items():
        if key == 'enum' and isinstance(value, dict) and isinstance(out.get('enum'), dict):
            merged = dict(out['enum'])
            for k, v in value.items():
                merged[k] = {**merged.get(k, {}), **v}
            out['enum'] = merged
        else:
            out[key] = copy.deepcopy(value)
    return out


def _merge_attrs(base: dict, over: dict) -> dict:
    out = {k: copy.deepcopy(v) for k, v in base.items()}
    for name, spec in over.items():
        out[name] = _merge_attr(out[name], spec) if name in out else copy.deepcopy(spec)
    return out


def strip_html(text: str | None) -> str:
    if not text:
        return ''
    text = re.sub(r'<br\s*/?>|</p>|</li>', ' ', text)
    text = re.sub(r'<[^>]+>', '', text)
    text = (text.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"')
            .replace('&amp;', '&').replace('&#39;', "'"))
    return re.sub(r'\s+', ' ', text).strip()


class SchemaLoader:
    def __init__(self, schema_dir, profiles=('host',)):
        self.root = Path(schema_dir)
        if not (self.root / 'dictionary.json').exists():
            raise SchemaError(f'{self.root} does not look like an OCSF schema folder '
                              '(dictionary.json is missing).')
        self.profiles = set(profiles)
        self.version = _read(self.root / 'version.json')['version']
        dictionary = _read(self.root / 'dictionary.json')
        self.dict_attrs = dictionary['attributes']
        self.types = dictionary['types']['attributes']
        self.categories = _read(self.root / 'categories.json')['attributes']
        # Everything the loader skips, simplifies or ignores, so nothing is dropped silently.
        self.findings: list[dict] = []
        self._noted: set = set()
        self.raw_events = self._index('events')
        self.raw_objects = self._index('objects')
        self._resolved_events: dict[str, dict] = {}
        self._resolved_objects: dict[str, dict] = {}

    def _note(self, code, entity='', attribute='', detail=''):
        key = (code, entity, attribute)
        if key in self._noted:
            return
        self._noted.add(key)
        self.findings.append({'code': code, 'entity': entity, 'attribute': attribute, 'detail': detail})

    # -- file loading -----------------------------------------------------
    def _index(self, folder):
        out = {}
        for path in sorted((self.root / folder).rglob('*.json')):
            data = _read(path)
            name = data.get('name')
            if not name:
                self._note('file_without_name', detail=str(path.relative_to(self.root)).replace('\\', '/'))
                continue
            if name in out:
                raise SchemaError(f'Duplicate {folder} name "{name}" ({path})')
            data['_path'] = str(path.relative_to(self.root)).replace('\\', '/')
            out[name] = data
        return out

    def _expand_includes(self, attrs: dict) -> dict:
        """Apply ``$include`` inside an attributes block."""
        attrs = dict(attrs or {})
        includes = attrs.pop('$include', [])
        if isinstance(includes, str):
            includes = [includes]
        merged: dict = {}
        for rel in includes:
            inc = _read(self.root / rel)
            is_profile = inc.get('meta') == 'profile' or rel.startswith('profiles/')
            annotations = inc.get('annotations', {})
            inc_attrs = self._expand_includes(inc.get('attributes', {}))
            for name, spec in inc_attrs.items():
                spec = {**annotations, **spec}
                if is_profile and 'profile' not in spec:
                    spec['profile'] = inc.get('name')
                merged[name] = _merge_attr(merged[name], spec) if name in merged else spec
        return _merge_attrs(merged, attrs)

    # -- inheritance ------------------------------------------------------
    def _resolve(self, name, raw_index, cache, kind, chain=()):
        if name in cache:
            return cache[name]
        if name not in raw_index:
            raise SchemaError(f'Unknown {kind} "{name}"')
        if name in chain:
            raise SchemaError(f'Inheritance loop: {" -> ".join(chain + (name,))}')
        raw = raw_index[name]
        own_attrs = self._expand_includes(raw.get('attributes', {}))
        parent_name = raw.get('extends')
        if parent_name and parent_name != name and parent_name in raw_index:
            parent = self._resolve(parent_name, raw_index, cache, kind, chain + (name,))
            attrs = _merge_attrs(parent['attributes'], own_attrs)
            inherited = {k: parent[k] for k in ('category', 'constraints') if k in parent}
            lineage = parent['lineage'] + [parent_name]
        else:
            attrs, inherited, lineage = own_attrs, {}, []
        node = {
            'name': name,
            'caption': raw.get('caption', name),
            'description': raw.get('description', ''),
            'attributes': attrs,
            'lineage': lineage,
            'source': raw['_path'],
            **inherited,
        }
        for key in ('category', 'uid', 'constraints', 'observable', '@deprecated'):
            if key in raw:
                node[key] = raw[key]
        cache[name] = node
        return node

    def event(self, name):
        return self._resolve(name, self.raw_events, self._resolved_events, 'event class')

    def object(self, name):
        return self._resolve(name, self.raw_objects, self._resolved_objects, 'object')

    # -- attribute finishing ----------------------------------------------
    def _base_type(self, type_name):
        """Follow ``foo_t -> string_t`` chains down to a primitive."""
        seen = set()
        while type_name in self.types and type_name not in PRIMITIVE_BASE:
            if type_name in seen:
                break
            seen.add(type_name)
            nxt = self.types[type_name].get('type')
            if not nxt:
                break
            type_name = nxt
        return type_name

    def _type_constraints(self, type_name):
        """Collect regex / max_len / range from the type and its parents."""
        out = {}
        while type_name in self.types:
            t = self.types[type_name]
            for key in ('regex', 'max_len', 'range', 'values'):
                if key in t and key not in out:
                    out[key] = t[key]
            nxt = t.get('type')
            if not nxt or nxt == type_name:
                break
            type_name = nxt
        return out

    def _finish_attrs(self, entity):
        out = {}
        ename = entity['name']
        for name, spec in sorted(entity['attributes'].items()):
            if not isinstance(spec, dict):
                self._note('not_a_definition', ename, name, f'value is {type(spec).__name__}, not an attribute definition')
                continue
            profile = spec.get('profile')
            if profile and profile not in self.profiles:
                self._note('profile_off', ename, name, profile)
                continue
            base = self.dict_attrs.get(name)
            if base is None:
                raise SchemaError(f'{entity["name"]}.{name} is not in dictionary.json')
            full = _merge_attr(base, spec)
            if '@deprecated' in full:
                since = (full['@deprecated'] or {}).get('since', '?') if isinstance(full['@deprecated'], dict) else '?'
                self._note('deprecated_attribute', ename, name, f'deprecated since {since}')
                continue  # deprecated upstream -> not generated for new installs
            if full.get('requirement', 'optional') not in REQUIREMENTS:
                self._note('bad_requirement', ename, name, f'"{full.get("requirement")}" treated as optional')
            type_name = full.get('type', 'string_t')
            attr = {
                'caption': full.get('caption', name),
                'description': strip_html(full.get('description')),
                'requirement': full.get('requirement', 'optional'),
                'group': full.get('group', ''),
                'is_array': bool(full.get('is_array')),
                'type': type_name,
            }
            if attr['requirement'] not in REQUIREMENTS:
                attr['requirement'] = 'optional'
            if type_name in self.types:
                attr['base_type'] = self._base_type(type_name)
                attr.update(self._type_constraints(type_name))
            elif type_name == 'object' or type_name not in self.raw_objects:
                if type_name == 'object':
                    self._note('generic_object', ename, name, 'type "object": any JSON accepted, contents not checked')
                else:
                    self._note('unknown_type', ename, name, f'type "{type_name}" is not a known type or object')
                attr['base_type'] = 'json_t'
            else:
                attr['object_type'] = type_name
                attr['base_type'] = 'object'
            if attr.get('base_type') == 'json_t' and type_name != 'object' and type_name in self.types:
                self._note('free_json', ename, name, f'type "{type_name}": any JSON accepted, contents not checked')
            if isinstance(full.get('enum'), dict) and full['enum']:
                attr['enum'] = {
                    str(k): {'caption': v.get('caption', str(k)),
                             'description': strip_html(v.get('description'))}
                    for k, v in sorted(full['enum'].items(), key=lambda kv: _enum_sort(kv[0]))
                }
            for key in ('sibling', 'profile', 'observable'):
                if full.get(key) is not None:
                    attr[key] = full[key]
            out[name] = attr
        return out

    def _note_deprecated_entity(self, kind, node):
        dep = node.get('@deprecated')
        if dep:
            dep = dep if isinstance(dep, dict) else {}
            use = ', '.join(dep.get('superseded_by', [])) or '?'
            self._note('deprecated_entity', node['name'], '',
                       f'{kind} deprecated by OCSF since {dep.get("since", "?")}; still generated. Replacement: {use}')

    def _object_entry(self, name):
        obj = self.object(name)
        self._note_deprecated_entity('object', obj)
        return {
            'kind': 'object',
            'name': name,
            'caption': obj['caption'],
            'description': strip_html(obj['description']),
            'lineage': obj['lineage'],
            'source': obj['source'],
            'constraints': obj.get('constraints', {}),
            'observable': obj.get('observable'),
            'attributes': self._finish_attrs(obj),
        }

    # -- public -----------------------------------------------------------
    # Base templates that are not real, storable objects.
    ABSTRACT_OBJECTS = ('object',)

    def concrete_events(self) -> list[str]:
        """Every event class that has a uid (base / category classes have none)."""
        return sorted(n for n, raw in self.raw_events.items() if 'uid' in raw and not n.startswith('_'))

    def concrete_objects(self) -> list[str]:
        """Every object except the ``_name`` mixins and the generic base object."""
        return sorted(n for n in self.raw_objects
                      if not n.startswith('_') and n not in self.ABSTRACT_OBJECTS)

    # Keys the schema uses that this app reads but does not act on.
    IGNORED_KEYS = {
        'observable': 'Observable type ids (used by OCSF to build the "observables" list). Not generated or checked.',
        'associations': 'Hints that two attributes describe the same thing (e.g. user <-> dst_endpoint). Not enforced.',
        'references': 'Links to outside documentation. Not shown.',
        'suppress_checks': 'Instructions for the official OCSF validator. Not used.',
        'source': 'Notes on where a value usually comes from. Not used.',
    }
    SUPPORTED_CONSTRAINTS = ('at_least_one', 'just_one')

    def _schema_wide_findings(self):
        """Features found anywhere in the schema folder that are not applied."""
        counts = {k: 0 for k in self.IGNORED_KEYS}
        raw_all = list(self.raw_events.values()) + list(self.raw_objects.values())
        for raw in raw_all:
            for key in counts:
                counts[key] += key in raw
            for spec in (raw.get('attributes') or {}).values():
                if isinstance(spec, dict):
                    for key in counts:
                        counts[key] += key in spec
            for cname in (raw.get('constraints') or {}):
                if cname not in self.SUPPORTED_CONSTRAINTS:
                    self._note('unsupported_constraint', raw['name'], '', f'constraint "{cname}" is not enforced')
        for spec in list(self.dict_attrs.values()) + list(self.types.values()):
            for key in counts:
                counts[key] += key in spec
        for key, n in counts.items():
            if n:
                self._note('ignored_key', '', key, f'{n} uses. {self.IGNORED_KEYS[key]}')
        ext = self.root / 'extensions'
        if ext.is_dir():
            names = sorted(p.name for p in ext.iterdir() if p.is_dir())
            if names:
                self._note('extensions_not_loaded', '', '', 'extensions folder not read: ' + ', '.join(names))
        prof_dir = self.root / 'profiles'
        if prof_dir.is_dir():
            off = sorted(p.stem for p in prof_dir.glob('*.json') if p.stem not in self.profiles)
            if off:
                self._note('profiles_available_off', '', '', 'switched off: ' + ', '.join(off))

    def report(self) -> list[dict]:
        """Every skipped / simplified / ignored schema feature found so far, sorted."""
        self._schema_wide_findings()
        return sorted(self.findings, key=lambda f: (f['code'], f['entity'], f['attribute']))

    def resolve(self, class_names, depth=3, all_objects=False):
        """Resolve the given classes plus the objects they reference.

        With ``all_objects`` every concrete object is included as well, even
        ones no selected class points to (they start at depth 1).
        """
        events = {}
        for cname in class_names:
            ev = self.event(cname)
            if 'uid' not in ev:
                raise SchemaError(f'"{cname}" is not a concrete event class (no uid).')
            events[cname] = self._finish_event(ev)

        objects, object_depth = {}, {}
        queue = deque()
        for ev in events.values():
            for attr in ev['attributes'].values():
                if attr.get('object_type'):
                    queue.append((attr['object_type'], 1))
        # With all_objects the depth limit no longer decides what is included, but
        # each object still records its real distance from the nearest Log.
        limit = float('inf') if all_objects else depth
        while queue:
            name, d = queue.popleft()
            if d > limit or (name in object_depth and object_depth[name] <= d):
                continue
            object_depth[name] = d
            if name not in objects:
                objects[name] = self._object_entry(name)
            for attr in objects[name]['attributes'].values():
                if attr.get('object_type'):
                    queue.append((attr['object_type'], d + 1))
        if all_objects:
            # Objects no selected class reaches: included, with no depth ("standalone").
            for name in self.concrete_objects():
                if name not in objects:
                    objects[name] = self._object_entry(name)
                    object_depth[name] = None

        # Object references that fall outside the depth limit become JSON.
        def demote(entity):
            for aname, attr in entity['attributes'].items():
                if attr.get('object_type') and attr['object_type'] not in objects:
                    self._note('out_of_scope_link', entity['name'], aname,
                               f'links to "{attr["object_type"]}", which is outside the depth limit: stored as JSON')
                    attr['base_type'] = 'json_t'
                    attr['out_of_scope_object'] = attr.pop('object_type')
        for ent in list(events.values()) + list(objects.values()):
            demote(ent)
        for name, d in object_depth.items():
            objects[name]['depth'] = d

        used_categories = {ev['category'] for ev in events.values()}
        return {
            'ocsf_version': self.version,
            'profiles': sorted(self.profiles),
            'depth': depth,
            'all_objects': bool(all_objects),
            'classes': list(class_names),
            'categories': {
                name: {'uid': c['uid'], 'caption': c['caption'],
                       'description': strip_html(c.get('description')),
                       'in_scope': name in used_categories}
                for name, c in sorted(self.categories.items(), key=lambda kv: kv[1]['uid'])
            },
            'types': {k: {kk: vv for kk, vv in v.items() if kk in ('caption', 'regex', 'max_len', 'range', 'type')}
                      for k, v in sorted(self.types.items())},
            'events': events,
            'objects': dict(sorted(objects.items())),
        }

    def _finish_event(self, ev):
        cat_name = ev.get('category')
        if cat_name not in self.categories:
            raise SchemaError(f'Event {ev["name"]} has unknown category {cat_name!r}')
        cat = self.categories[cat_name]
        self._note_deprecated_entity('event class', ev)
        class_uid = cat['uid'] * 1000 + ev['uid']
        attrs = self._finish_attrs(ev)
        # Fill in the values that OCSF derives from the class itself.
        if 'category_uid' in attrs:
            attrs['category_uid']['enum'] = {str(cat['uid']): {'caption': cat['caption'], 'description': ''}}
        if 'class_uid' in attrs:
            attrs['class_uid']['enum'] = {str(class_uid): {'caption': ev['caption'], 'description': ''}}
        if 'type_uid' in attrs and 'activity_id' in attrs:
            attrs['type_uid']['enum'] = {
                str(class_uid * 100 + int(k)): {'caption': f'{ev["caption"]}: {v["caption"]}', 'description': ''}
                for k, v in attrs['activity_id'].get('enum', {}).items()
            }
        return {
            'kind': 'event',
            'name': ev['name'],
            'caption': ev['caption'],
            'description': strip_html(ev['description']),
            'uid': ev['uid'],
            'class_uid': class_uid,
            'category': cat_name,
            'category_uid': cat['uid'],
            'lineage': ev['lineage'],
            'source': ev['source'],
            'constraints': ev.get('constraints', {}),
            'attributes': attrs,
        }


def _enum_sort(key):
    try:
        return (0, int(key), '')
    except ValueError:
        return (1, 0, key)
