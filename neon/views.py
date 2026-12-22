import json

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import ProtectedError, Q
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.timesince import timesince
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from ocsf import api, records, registry, validation

from . import achievements, picture, readlog, samples
from .context_processors import hud_status
from .models import AchievementUnlock, Activity

FRIENDLY = {'event': ('Logs', 'Log', 'logs'), 'object': ('Components', 'Component', 'components')}
EVENT_COLUMNS = ('activity_id', 'time', 'severity_id', 'status_id')


def _crumbs(*items):
    return [{'label': label, 'url': url} for label, url in items]


def _ent_or_404(name, kind=None):
    ent = registry.entity(name)
    if not ent or (kind and ent['kind'] != kind):
        raise Http404('Unknown entity')
    return ent


def list_url(ent):
    return reverse('neon:entity_list', args=[FRIENDLY[ent['kind']][2], ent['name']])


def home(request):
    """The front page: paste a log, see each value find its place in OCSF."""
    cats = registry.info()['categories']
    types = {}
    for ent in registry.entities('event'):
        types.setdefault(cats[ent['category']]['caption'], []).append((ent['name'], ent['caption']))
    return render(request, 'neon/home.html', {
        'title': 'Turn a log into OCSF', 'tries': samples.TRY, 'types': sorted(types.items()),
        'page_data': {'tries': samples.TRY, 'first': readlog.read(samples.TRY[0]['raw']), 'version': registry.info().get('ocsf_version')},
    })


@require_POST
def read_log(request):
    """Read a pasted log for the front page. Nothing is stored; saving goes through the normal API."""
    try:
        body = json.loads(request.body)
        raw, entity = body['raw'], body.get('entity') or ''
        place = [{'path': str(p['path']), 'start': int(p['start']), 'end': int(p['end'])} for p in body.get('place', [])[:50]]
        drop = [str(p) for p in body.get('drop', [])[:50]]
    except (ValueError, KeyError, TypeError, AttributeError):
        return JsonResponse({'ok': False, 'error': 'Could not read the request.'}, status=400)
    if not isinstance(raw, str) or len(raw) > readlog.MAX_LENGTH:
        return JsonResponse({'ok': False, 'error': f'Paste one log at a time, up to {readlog.MAX_LENGTH:,} characters.'}, status=400)
    ent = registry.entity(entity) if entity and isinstance(entity, str) else None
    if entity and (not ent or ent['kind'] != 'event'):
        return JsonResponse({'ok': False, 'error': 'Unknown log type.'}, status=400)
    if any(not 0 <= p['start'] < p['end'] <= len(raw) for p in place):
        return JsonResponse({'ok': False, 'error': 'That piece is not in the log.'}, status=400)
    return JsonResponse({'ok': True, **readlog.read(raw, entity, place, drop)})


def home_classic(request):
    """The previous front page, kept as a backup. Not in the menu."""
    data = samples.page_data()
    return render(request, 'neon/home_classic.html', {
        'title': 'What OCSF does', 'samples': data['samples'], 'shape': data['shape'], 'questions': data['questions'],
        'page_data': {'samples': data['samples'], 'questions': data['questions'], 'version': registry.info().get('ocsf_version')},
    })


# -- recent activity as JSON -------------------------------------------------
FEED_VERB = {'create': 'New', 'update': 'Updated', 'delete': 'Deleted', 'fail': 'Save blocked', 'achievement': 'Achievement',
             'tutorial': 'Finished the guided first record', 'map': 'Map opened', 'import': 'Imported'}
FEED_TONE = {'create': 'heal', 'import': 'heal', 'delete': 'err', 'fail': 'err', 'achievement': 'warn', 'tutorial': 'warn'}


def _feed_item(act, now):
    ent = registry.entity(act.entity) if act.entity else None
    url = None
    if act.record_id and act.kind not in ('delete', 'fail') and ent:
        url = reverse('neon:entry_detail', args=[act.entity, act.record_id])
    return {
        'id': act.pk, 'kind': act.kind, 'verb': FEED_VERB.get(act.kind, act.kind), 'label': act.label,
        'entity': act.entity, 'caption': ent['caption'] if ent else '', 'friendly': ('Log' if ent and ent['kind'] == 'event' else 'Component') if ent else '',
        'url': url, 'iso': act.created_at.isoformat(), 'ago': timesince(act.created_at, now).split(',')[0] + ' ago',
        'demo': act.demo, 'tone': FEED_TONE.get(act.kind, 'ok'),
    }


def _numbers():
    ents = registry.entities()
    counts = {e['name']: api.count(e['name']) for e in ents}
    logs = sum(counts[e['name']] for e in ents if e['kind'] == 'event')
    comps = sum(counts[e['name']] for e in ents if e['kind'] == 'object')
    ach = achievements.status()
    return {
        'logs': logs, 'components': comps, 'total': logs + comps,
        'component_kinds_used': sum(1 for e in ents if e['kind'] == 'object' and counts[e['name']]),
        'component_kinds': sum(1 for e in ents if e['kind'] == 'object'),
        'log_kinds': sum(1 for e in ents if e['kind'] == 'event'),
        'achievements': sum(a['unlocked'] for a in ach), 'achievements_total': len(ach),
        'quests': Activity.objects.exclude(kind='visit').count(),
        'blocked': Activity.objects.filter(kind='fail').count(),
    }


def feed(request):
    """New activity since ?after=<id>."""
    now = timezone.now()
    try:
        after = int(request.GET.get('after') or 0)
    except ValueError:
        after = 0
    qs = Activity.objects.exclude(kind='visit')
    items = [_feed_item(a, now) for a in (qs.filter(pk__gt=after)[:12] if after else qs[:12])]
    return JsonResponse({'ok': True, 'items': items, 'numbers': _numbers()})


# Where the "next goal" button on the dashboard leads, per achievement ('explore' = the next unopened Log type).
GOAL_ACTION = {
    'first_entry': ('Add a record', '/entry/user/new/?tutorial=1'), 'mission_zero': ('Start', '/entry/user/new/?tutorial=1'),
    'scout': ('Explore the next one', 'explore'), 'explorer': ('Explore the next one', 'explore'),
    'flawless': ('Add a record', '/entry/user/new/'), 'linked': ('Add a linked record', '/entry/authentication/new/'),
    'spotless': ('Add a record', '/entry/user/new/'), 'cartographer': ('Open the map', '/map/'),
    'collector': ('Pick a Component', '/components/'), 'courier': ('Translate a sample log', '/'),
}


@never_cache   # going Back after exploring must show the new progress
def hud(request):
    seen = achievements.explored()
    logs = [{'name': e['name'], 'caption': e['caption'], 'count': api.count(e['name']), 'url': list_url(e),
             'map_url': f"{reverse('neon:map')}?focus={e['name']}", 'seen': e['name'] in seen, 'category': e.get('category')}
            for e in registry.entities('event')]
    logs.sort(key=lambda l: (-l['count'], l['caption']))
    tiles = []
    for name, cat in registry.info().get('categories', {}).items():
        members = [l for l in logs if l['category'] == name]
        tiles.append({'name': name, 'caption': cat['caption'], 'uid': cat['uid'], 'description': cat['description'],
                      'logs': members, 'count': sum(l['count'] for l in members), 'seen': sum(l['seen'] for l in members)})
    tiles.sort(key=lambda t: (not t['logs'], t['uid']))
    comps = registry.entities('object')
    comp_counts = sorted(((api.count(e['name']), e) for e in comps), key=lambda x: (-x[0], x[1]['caption']))
    ach = achievements.status()
    # Closest to done first; the guided record comes first for someone who has not saved anything.
    todo = sorted((a for a in ach if not a['unlocked']), key=lambda a: (a['key'] != 'first_entry', -a['percent']))
    next_log = next((l for l in logs if not l['seen']), None)
    goal = todo[0] if todo else None
    if goal:
        text, url = GOAL_ACTION[goal['key']]
        goal = {**goal, 'action': text, 'url': url if url != 'explore' else next_log['url'] if next_log else reverse('neon:entity_index', args=['logs'])}
    return render(request, 'neon/hud.html', {
        'title': 'Dashboard', 'tiles': tiles, 'seen': len(seen), 'log_kinds': len(logs),
        'seen_pct': round(len(seen) * 100 / max(1, len(logs))), 'next_log': next_log,
        'component_total': sum(c for c, _ in comp_counts),
        'component_kinds': len(comps),
        'top_components': [{'caption': e['caption'], 'name': e['name'], 'count': c, 'url': list_url(e)}
                           for c, e in comp_counts[:5] if c],
        'quests': Activity.objects.exclude(kind='visit')[:7],
        'goal': goal, 'todo': todo[1:5], 'ach_total': len(ach), 'ach_unlocked': len(ach) - len(todo),
        'crumbs': _crumbs(('Home', reverse('neon:boot')), ('Dashboard', None)),
    })


def category_latest(request, name):
    """The newest records of one category, for an opened dashboard tile."""
    now = timezone.now()
    found = [(obj, ent) for ent in registry.entities('event') if ent.get('category') == name
             for obj in registry.model_for(ent['name']).objects.order_by('-ocsf_created_at', '-pk')[:5]]
    if not found and name not in registry.info().get('categories', {}):
        raise Http404('Unknown category')
    found.sort(key=lambda f: f[0].ocsf_created_at, reverse=True)
    return JsonResponse({'ok': True, 'records': [
        {'label': str(o), 'caption': e['caption'], 'url': reverse('neon:entry_detail', args=[e['name'], o.pk]),
         'ago': timesince(o.ocsf_created_at, now).split(',')[0] + ' ago'} for o, e in found[:5]]})


def _index_groups(kind, items):
    """Split a long Logs / Components list into a few labelled groups (busiest first inside each)."""
    by_count = lambda i: (-i['count'], i['caption'])
    groups = []
    if kind == 'event':
        cats = registry.info().get('categories', {})
        for name, cat in sorted(cats.items(), key=lambda kv: kv[1]['uid']):
            members = sorted((i for i in items if i['category'] == name), key=by_count)
            if members:
                groups.append({'title': cat['caption'], 'ocsf': f'category {name}, uid {cat["uid"]}', 'slug': f'cat-{name}',
                               'note': cat.get('description', ''), 'items': members,
                               'used': any(i['count'] for i in members)})
        groups.sort(key=lambda g: not g['used'])  # categories holding entries first (stable: uid order otherwise)
        return groups
    in_use = sorted((i for i in items if i['count']), key=lambda i: (-i['count'], i['depth'] or 9, i['caption']))
    if in_use:
        groups.append({'title': 'In use', 'slug': 'in-use', 'ocsf': 'has records', 'note': 'Components that already hold records.', 'items': in_use})
    rest = [i for i in items if not i['count']]
    tiers = [
        ('Tier 1', 'depth 1', 'Linked straight from a Log.', lambda d: d == 1),
        ('Tier 2', 'depth 2', 'Linked from a tier 1 Component.', lambda d: d == 2),
        ('Tier 3 and beyond', 'depth 3+', 'Deeper parts, reached through other Components.', lambda d: d is not None and d >= 3),
        ('Standalone', 'no Log links here', 'Part of OCSF, but no Log points to it. You can still add records.', lambda d: d is None),
    ]
    for title, ocsf, note, test in tiers:
        members = sorted((i for i in rest if test(i['depth'])), key=lambda i: i['caption'])
        if members:
            groups.append({'title': title, 'slug': title.lower().replace(' ', '-'), 'ocsf': ocsf, 'note': note, 'items': members})
    return groups


def entity_index(request, section):
    kind = 'event' if section == 'logs' else 'object'
    plural, singular, _ = FRIENDLY[kind]
    items = []
    for ent in registry.entities(kind):
        req_specs = [f for f in ent['fields'].values() if f['requirement'] == 'required' and not f.get('deprecated')]
        req = [f['caption'] for f in req_specs]
        cons = ent.get('constraints') or {}
        groups = [' / '.join(ent['fields'][n]['caption'] for n in cons.get(k, []) if n in ent['fields'])
                  for k in ('at_least_one', 'just_one') if cons.get(k)]
        items.append({'name': ent['name'], 'caption': ent['caption'], 'description': ent['description'],
                      'count': api.count(ent['name']), 'url': list_url(ent), 'fields': len(ent['fields']),
                      'required': req,
                      'required_manual': [f['caption'] for f in req_specs if f['ocsf'] not in registry.DERIVED_FIELDS],
                      'required_auto': [f['caption'] for f in req_specs if f['ocsf'] in registry.DERIVED_FIELDS],
                      'groups': groups, 'checks': len(req_specs) + len(groups), 'depth': ent.get('depth'), 'category': ent.get('category'),
                      'class_uid': ent.get('class_uid'),
                      'new_url': reverse('neon:mission_new', args=[ent['name']])})
    for it in items:
        it['key'] = f"{it['caption'].lower()} {it['name']}"
    return render(request, 'neon/entity_index.html', {
        'title': plural, 'kind': kind, 'singular': singular, 'items': items,
        'groups': _index_groups(kind, items), 'in_use': sum(1 for i in items if i['count']),
        'crumbs': _crumbs(('Home', reverse('neon:boot')), (plural, None)),
    })


def _columns(ent):
    fields = ent['fields']
    if ent['kind'] == 'event':
        cols = [fields[n] for n in EVENT_COLUMNS if n in fields]
    else:
        cols = [f for f in registry.ordered_fields(ent)
                if f['kind'] in ('primitive', 'enum') and not f.get('deprecated')
                and f['ocsf'] not in registry.DERIVED_FIELDS and f['requirement'] != 'optional'][:4]
    return cols


def entity_list(request, section, name):
    kind = 'event' if section == 'logs' else 'object'
    ent = _ent_or_404(name, kind)
    model = registry.model_for(name)
    plural, singular, _ = FRIENDLY[kind]
    if kind == 'event' and not Activity.objects.filter(kind='visit', entity=name).exists():
        Activity.objects.create(kind='visit', entity=name, label=ent['caption'])
        achievements.evaluate()
    qs = model.objects.order_by('-pk')
    q = (request.GET.get('q') or '').strip()
    if q:
        cond = Q(pk=int(q)) if q.isdigit() else Q()
        for spec in ent['fields'].values():
            if spec['kind'] == 'primitive' and spec['family'] == 'str':
                cond |= Q(**{spec['field'] + '__icontains': q})
        qs = qs.filter(cond)
    page = Paginator(qs, 25).get_page(request.GET.get('page'))
    cols = _columns(ent)
    return render(request, 'neon/entity_list.html', {
        'title': ent['caption'], 'ent': ent, 'kind': kind, 'singular': singular, 'plural': plural,
        'page': page, 'cols': cols, 'q': q, 'total': model.objects.count(),
        'new_url': reverse('neon:mission_new', args=[name]),
        'crumbs': _crumbs(('Home', reverse('neon:boot')),
                          (plural, reverse('neon:entity_index', args=[section])), (ent['caption'], None)),
    })


def entry_detail(request, name, pk):
    ent = _ent_or_404(name)
    model = registry.model_for(name)
    obj = model.objects.filter(pk=pk).first()
    if obj is None:
        raise Http404('Entry not found')
    plural, singular, section = FRIENDLY[ent['kind']]
    issues = obj.ocsf_issues()
    by_field = {}
    for i in issues:
        by_field.setdefault(i['field'], []).append(i)
    filled, missing, hidden = [], [], []
    for spec in registry.ordered_fields(ent):
        row = {'spec': spec, 'issues': by_field.get(spec['ocsf'], []), 'links': None}
        if spec['kind'] == 'object':
            target = getattr(obj, spec['field'])
            row['links'] = [{'label': str(target), 'url': reverse('neon:entry_detail', args=[spec['family'][3:], target.pk])}] if target else []
            has = bool(target)
        elif spec['kind'] == 'object_array':
            items = list(getattr(obj, spec['field']).all())
            row['links'] = [{'label': str(t), 'url': reverse('neon:entry_detail', args=[spec['family'][4:], t.pk])} for t in items]
            has = bool(items)
        else:
            has = not validation.is_empty(getattr(obj, spec['field']))
        if has:
            filled.append(row)
        elif spec['requirement'] in ('required', 'recommended') and not spec.get('deprecated'):
            missing.append(row)
        else:
            hidden.append(row)
    used_by = [{'entity': e['caption'], 'label': str(o), 'via': via,
                'url': reverse('neon:entry_detail', args=[e['name'], o.pk])}
               for e, o, via in records.find_references(name, pk)]
    errs, warns = validation.errors(issues), validation.warnings(issues)
    return render(request, 'neon/entry_detail.html', {
        'title': str(obj), 'ent': ent, 'obj': obj, 'singular': singular,
        'filled': filled, 'missing': missing, 'hidden': hidden, 'used_by': used_by,
        'errors': errs, 'warnings': warns,
        'export': json.dumps(records.export(obj), indent=2, ensure_ascii=False, default=str),
        'edit_url': reverse('neon:mission_edit', args=[name, pk]),
        'delete_url': reverse('neon:entry_delete', args=[name, pk]),
        'crumbs': _crumbs(('Home', reverse('neon:boot')),
                          (plural, reverse('neon:entity_index', args=[section])),
                          (ent['caption'], list_url(ent)), (f'#{pk}', None)),
    })


def mission(request, name, pk=None):
    ent = _ent_or_404(name)
    plural, singular, section = FRIENDLY[ent['kind']]
    if pk is not None and not registry.model_for(name).objects.filter(pk=pk).exists():
        raise Http404('Entry not found')
    tutorial = request.GET.get('tutorial') == '1'
    config = {
        'entity': name, 'pk': pk, 'kind': ent['kind'], 'caption': ent['caption'],
        'tutorial': tutorial, 'listUrl': list_url(ent),
        'detailUrl': reverse('neon:entry_detail', args=[name, 0]).replace('/0/', '/{id}/'),
    }
    verb = 'Edit' if pk else 'New'
    return render(request, 'neon/mission.html', {
        'title': f'{verb} {ent["caption"]} record', 'ent': ent, 'singular': singular, 'pk': pk,
        'config': config, 'tutorial': tutorial,
        'crumbs': _crumbs(('Home', reverse('neon:boot')),
                          (plural, reverse('neon:entity_index', args=[section])),
                          (ent['caption'], list_url(ent)),
                          *([(f'#{pk}', reverse('neon:entry_detail', args=[name, pk]))] if pk else []),
                          ('Edit' if pk else 'New', None)),
    })


@require_POST
def entry_delete(request, name, pk):
    ent = _ent_or_404(name)
    obj = registry.model_for(name).objects.filter(pk=pk).first()
    if obj is None:
        raise Http404('Entry not found')
    label = str(obj)
    try:
        records.delete_record(name, obj)
    except ProtectedError as exc:
        messages.error(request, f'Not deleted: {exc.args[0]} Remove those links first.')
        return redirect('neon:entry_detail', name=name, pk=pk)
    messages.success(request, f'Deleted {ent["caption"]} record "{label}".')
    return redirect(list_url(ent))


MAP_START = 'authentication'


def relationship_map(request):
    if not Activity.objects.filter(kind='map').exists():
        Activity.objects.create(kind='map', label='Opened the relationship map')
        achievements.evaluate()
    ents = registry.entities()
    names = {e['name'] for e in ents}
    focus = request.GET.get('focus')
    if focus not in names:
        focus = MAP_START if MAP_START in names else ents[0]['name']
    return render(request, 'neon/map.html', {
        'title': 'Relationship map', 'focus': focus,
        'index': [{'name': e['name'], 'label': e['caption'], 'kind': e['kind']} for e in ents],
        'crumbs': _crumbs(('Home', reverse('neon:boot')), ('Map', None)),
    })


def _link_specs(ent):
    """The fields of a type that point at another type, as (field, target type)."""
    for spec in registry.ordered_fields(ent):
        if spec['kind'] in ('object', 'object_array') and not spec.get('deprecated'):
            target = registry.entity(spec['family'].split(':', 1)[1])
            if target:
                yield spec, target


def links(request, name):
    """One type and its direct links, both ways. The map asks for one type at a time."""
    ent = _ent_or_404(name)
    out = [{'field': spec['ocsf'], 'name': t['name'], 'label': t['caption'], 'many': spec['kind'] == 'object_array',
            'requirement': spec['requirement'], 'links': sum(1 for _ in _link_specs(t)), 'caption': spec['caption'],
            'primary': spec.get('group') == 'primary', 'zone': picture.look(t['name'])[0], 'icon': picture.look(t['name'])[1]}
           for spec, t in _link_specs(ent)]
    drawn = picture.choose(out)
    for link in out:
        link['drawn'] = link['field'] in drawn
    rank = {'required': 0, 'recommended': 1}
    out.sort(key=lambda l: rank.get(l['requirement'], 2))
    cats = registry.info().get('categories', {})
    sources, siblings = {}, []
    if ent['kind'] == 'event':
        siblings = [{'name': e['name'], 'label': e['caption']} for e in registry.entities('event')
                    if e.get('category') == ent.get('category') and e['name'] != name]
    for src in registry.entities():
        fields = [spec['ocsf'] for spec, t in _link_specs(src) if t['name'] == name] if src['name'] != name else []
        if fields:
            sources.setdefault(src.get('category') if src['kind'] == 'event' else '', []).append(
                {'name': src['name'], 'label': src['caption'], 'fields': fields})
    groups = [{'key': key or 'components', 'title': cats.get(key, {}).get('caption', key) if key else 'Components',
               'kind': 'Logs' if key else '', 'items': sorted(items, key=lambda i: i['label'])}
              for key, items in sorted(sources.items(), key=lambda kv: (cats.get(kv[0], {}).get('uid', 99), kv[0] or ''))]
    return JsonResponse({
        'ok': True, 'name': name, 'label': ent['caption'], 'kind': ent['kind'], 'description': strip_tags(ent['description']),
        'category': cats.get(ent.get('category'), {}).get('caption', ''), 'count': api.count(name),
        'url': list_url(ent), 'new_url': reverse('neon:mission_new', args=[name]), 'icon': picture.look(name)[1],
        'values': [s['caption'] for s in registry.ordered_fields(ent) if not s['kind'].startswith('object') and not s.get('deprecated')][:8],
        'out': out, 'in': groups, 'in_total': sum(len(g['items']) for g in groups), 'siblings': siblings,
    })


def quests(request):
    page = Paginator(Activity.objects.exclude(kind='visit'), 40).get_page(request.GET.get('page'))
    return render(request, 'neon/quests.html', {
        'title': 'Recent activity', 'page': page,
        'crumbs': _crumbs(('Home', reverse('neon:boot')), ('Recent activity', None)),
    })


def achievements_view(request):
    ach = achievements.status()
    return render(request, 'neon/achievements.html', {
        'title': 'Achievements', 'achievements': ach, 'unlocked': sum(a['unlocked'] for a in ach),
        'crumbs': _crumbs(('Home', reverse('neon:boot')), ('Achievements', None)),
    })


# -- small JSON endpoints used by the page scripts ---------------------------
@require_POST
def track(request):
    try:
        data = json.loads(request.body or b'{}')
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': 'Body is not valid JSON.'}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({'ok': False, 'error': 'Body must be a JSON object.'}, status=400)
    if data.get('kind') == 'fail':
        entity = str(data.get('entity') or '')
        try:
            errors = max(0, min(int(data.get('errors') or 0), 10_000))
        except (TypeError, ValueError):
            errors = 0
        Activity.objects.create(kind='fail', entity=entity[:80] if registry.entity(entity) else '',
                                errors=errors, label='Save blocked by missing or invalid fields')
    return JsonResponse({'ok': True})


def progress(request):
    """Read-only: XP and achievements not yet shown. Showing them is confirmed by progress_seen."""
    unseen = list(AchievementUnlock.objects.filter(seen=False))
    by_key = achievements.BY_KEY
    return JsonResponse({
        'ok': True, 'hud': hud_status(request)['hud'],
        'new_achievements': [{'key': u.key, 'title': by_key[u.key].title, 'description': by_key[u.key].description, 'icon': by_key[u.key].icon}
                             for u in unseen if u.key in by_key],
    })


@require_POST
def progress_seen(request):
    """The page showed these achievement banners: don't show them again."""
    try:
        keys = json.loads(request.body or b'{}').get('keys', [])
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        return JsonResponse({'ok': False, 'error': 'Body must be {"keys": [...]}.'}, status=400)
    if not isinstance(keys, list):
        return JsonResponse({'ok': False, 'error': 'keys must be a list.'}, status=400)
    keys = [k for k in keys if isinstance(k, str)][:100]
    done = AchievementUnlock.objects.filter(seen=False, key__in=keys).update(seen=True)
    return JsonResponse({'ok': True, 'marked': done})
