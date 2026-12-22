import json
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import ProtectedError, Q
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.timesince import timesince
from django.views.decorators.http import require_POST

from ocsf import api, records, registry, validation

from . import achievements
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


def boot(request):
    return render(request, 'neon/boot.html')


# -- the city: the main page, a hub of locations ------------------------------
# Order matches the hero towers in js/city.js (left to right).
LOCATIONS = [
    ('components', 'Components', 'Parts Market', 'objects', 'The reusable parts Logs link to: users, devices, endpoints.'),
    ('logs', 'Logs', 'The Archive', 'event classes', 'Records of things that happened, like sign-ins and connections.'),
    ('hud', 'HUD', 'Ops Spire', 'dashboard', 'Counts per category, recent activity and what to do next.'),
    ('map', 'Map', 'Relay Mast', 'schema graph', 'How every Log links to its Components, as a skill tree.'),
    ('quests', 'Quest log', 'Job Board', 'activity', 'Everything that happened here, newest first.'),
    ('achievements', 'Achievements', 'Hall of Records', 'milestones', 'Badges for learning OCSF.'),
]
LOC_INDEX = {key: i for i, (key, *_rest) in enumerate(LOCATIONS)}


def _loc_for(act):
    if act.kind in ('achievement', 'tutorial'):
        return LOC_INDEX['achievements']
    if act.kind == 'map':
        return LOC_INDEX['map']
    if act.kind == 'fail':
        return LOC_INDEX['hud']
    ent = registry.entity(act.entity) if act.entity else None
    if ent:
        return LOC_INDEX['logs'] if ent['kind'] == 'event' else LOC_INDEX['components']
    return LOC_INDEX['quests']


FEED_VERB = {'create': 'New', 'update': 'Updated', 'delete': 'Deleted', 'fail': 'Save blocked', 'achievement': 'Achievement',
             'tutorial': 'Mission 0 cleared', 'map': 'Map opened', 'import': 'Imported'}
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
        'demo': act.demo, 'tone': FEED_TONE.get(act.kind, 'ok'), 'loc': _loc_for(act),
    }


def _city_numbers():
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


def _hourly(now):
    """Entries written per hour over the last 24 hours (real activity, demo included)."""
    since = now - timedelta(hours=24)
    buckets = [0] * 24
    for ts in Activity.objects.filter(kind__in=('create', 'import'), created_at__gte=since).values_list('created_at', flat=True):
        idx = min(23, int((ts - since).total_seconds() // 3600))
        buckets[idx] += 1
    return buckets


def city(request):
    now = timezone.now()
    n = _city_numbers()
    stat = {
        'components': f"{n['components']} entr{'y' if n['components'] == 1 else 'ies'}",
        'logs': f"{n['logs']} entr{'y' if n['logs'] == 1 else 'ies'}",
        'hud': f"{n['total']} entr{'y' if n['total'] == 1 else 'ies'} in all",
        'map': f"{n['component_kinds'] + n['log_kinds']} nodes",
        'quests': f"{n['quests']} event{'' if n['quests'] == 1 else 's'}",
        'achievements': f"{n['achievements']} of {n['achievements_total']} unlocked",
    }
    urls = {'components': reverse('neon:entity_index', args=['components']), 'logs': reverse('neon:entity_index', args=['logs']),
            'hud': reverse('neon:hud'), 'map': reverse('neon:map'), 'quests': reverse('neon:quests'),
            'achievements': reverse('neon:achievements')}
    locs = [{'key': k, 'i': i, 'name': name, 'place': place, 'ocsf': ocsf, 'about': about, 'url': urls[k], 'stat': stat[k]}
            for i, (k, name, place, ocsf, about) in enumerate(LOCATIONS)]
    feed = [_feed_item(a, now) for a in Activity.objects.exclude(kind='visit')[:12]]
    hourly = _hourly(now)
    return render(request, 'neon/city.html', {
        'title': 'Lantern Reach', 'locations': locs, 'numbers': n, 'feed': feed,
        'feed_json': {'items': feed, 'latest': feed[0]['id'] if feed else 0},
        'hourly': hourly, 'hourly_max': max(hourly) or 1, 'has_demo': Activity.objects.filter(demo=True).exists(),
        'crumbs': _crumbs(('City', None)),
    })


def feed(request):
    """New quest-log events since ?after=<id>, for the city's live feed."""
    now = timezone.now()
    try:
        after = int(request.GET.get('after') or 0)
    except ValueError:
        after = 0
    qs = Activity.objects.exclude(kind='visit')
    items = [_feed_item(a, now) for a in (qs.filter(pk__gt=after)[:12] if after else qs[:12])]
    return JsonResponse({'ok': True, 'items': items, 'numbers': _city_numbers()})


def hud(request):
    info = registry.info()
    logs = registry.entities('event')
    log_counts = {e['name']: api.count(e['name']) for e in logs}
    tiles = []
    for name, cat in info.get('categories', {}).items():
        cat_logs = [{'name': e['name'], 'caption': e['caption'], 'count': log_counts[e['name']],
                     'url': list_url(e)} for e in logs if e.get('category') == name]
        cat_logs.sort(key=lambda l: (-l['count'], l['caption']))
        tiles.append({'name': name, 'caption': cat['caption'], 'uid': cat['uid'],
                      'description': cat['description'], 'in_scope': bool(cat_logs),
                      'logs': cat_logs, 'top_logs': cat_logs[:5], 'more_logs': max(0, len(cat_logs) - 5),
                      'more_url': reverse('neon:entity_index', args=['logs']) + f'#cat-{name}',
                      'count': sum(l['count'] for l in cat_logs)})
    tiles.sort(key=lambda t: (not t['in_scope'], t['uid']))
    comps = registry.entities('object')
    comp_counts = sorted(((api.count(e['name']), e) for e in comps), key=lambda x: (-x[0], x[1]['caption']))
    ach = achievements.status()
    return render(request, 'neon/hud.html', {
        'title': 'HUD', 'tiles': tiles,
        'component_total': sum(c for c, _ in comp_counts),
        'component_kinds': len(comps),
        'top_components': [{'caption': e['caption'], 'name': e['name'], 'count': c, 'url': list_url(e)}
                           for c, e in comp_counts[:5] if c],
        'quests': Activity.objects.exclude(kind='visit')[:7],
        'achievements': ach, 'ach_unlocked': sum(a['unlocked'] for a in ach),
        'tutorial_done': Activity.objects.filter(kind='tutorial').exists(),
        'crumbs': _crumbs(('City', reverse('neon:city')), ('HUD', None)),
    })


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
        groups.append({'title': 'In use', 'slug': 'in-use', 'ocsf': 'has entries', 'note': 'Components that already hold entries.', 'items': in_use})
    rest = [i for i in items if not i['count']]
    tiers = [
        ('Tier 1', 'depth 1', 'Linked straight from a Log.', lambda d: d == 1),
        ('Tier 2', 'depth 2', 'Linked from a tier 1 Component.', lambda d: d == 2),
        ('Tier 3 and beyond', 'depth 3+', 'Deeper parts, reached through other Components.', lambda d: d is not None and d >= 3),
        ('Standalone', 'no Log links here', 'Part of OCSF, but no Log points to it. You can still add entries.', lambda d: d is None),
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
        'crumbs': _crumbs(('City', reverse('neon:city')), (plural, None)),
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
        'crumbs': _crumbs(('City', reverse('neon:city')),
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
        'crumbs': _crumbs(('City', reverse('neon:city')),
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
        'title': f'{verb} {ent["caption"]} entry', 'ent': ent, 'singular': singular, 'pk': pk,
        'config': config, 'tutorial': tutorial,
        'crumbs': _crumbs(('City', reverse('neon:city')),
                          (plural, reverse('neon:entity_index', args=[section])),
                          (ent['caption'], list_url(ent)),
                          *([(f'#{pk}', reverse('neon:entry_detail', args=[name, pk]))] if pk else []),
                          ('Edit' if pk else 'New mission', None)),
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
    messages.success(request, f'Deleted {ent["caption"]} entry "{label}".')
    return redirect(list_url(ent))


def relationship_map(request):
    if not Activity.objects.filter(kind='map').exists():
        Activity.objects.create(kind='map', label='Opened the relationship map')
        achievements.evaluate()
    return render(request, 'neon/map.html', {
        'title': 'Relationship map',
        'crumbs': _crumbs(('City', reverse('neon:city')), ('Map', None)),
    })


def quests(request):
    page = Paginator(Activity.objects.exclude(kind='visit'), 40).get_page(request.GET.get('page'))
    return render(request, 'neon/quests.html', {
        'title': 'Quest log', 'page': page,
        'crumbs': _crumbs(('City', reverse('neon:city')), ('Quest log', None)),
    })


def achievements_view(request):
    ach = achievements.status()
    return render(request, 'neon/achievements.html', {
        'title': 'Achievements', 'achievements': ach, 'unlocked': sum(a['unlocked'] for a in ach),
        'crumbs': _crumbs(('City', reverse('neon:city')), ('Achievements', None)),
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
