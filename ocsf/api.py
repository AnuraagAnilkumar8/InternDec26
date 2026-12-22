"""
Small JSON API so a frontend can discover entities and work with records.

GET    /api/meta/                              schema version, database status, totals
GET    /api/categories/                        OCSF categories with entry counts
GET    /api/entities/                          every entity (Logs = events, Components = objects)
GET    /api/entities/<name>/                   one entity with its fields
POST   /api/entities/<name>/validate/          validate a JSON body, returns issues + integrity
GET    /api/entities/<name>/records/?q=        list entries (id + label)
POST   /api/entities/<name>/records/           create (links: ids or nested objects)
GET    /api/entities/<name>/records/<id>/      one entry (?format=ocsf for nested OCSF JSON)
PUT    /api/entities/<name>/records/<id>/      update
DELETE /api/entities/<name>/records/<id>/      delete (refused while other entries link to it)
GET    /api/graph/                             nodes + edges for the relationship map
"""
from __future__ import annotations

import json

from django.conf import settings
from django.db import connection
from django.db.models import ProtectedError, Q
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from . import records, registry, validation


def _err(message, status=400, **extra):
    return JsonResponse({'ok': False, 'error': message, **extra}, status=status)


def _body(request):
    try:
        data = json.loads(request.body or b'{}')
    except json.JSONDecodeError as exc:
        raise ValueError(f'Body is not valid JSON: {exc}') from exc
    if not isinstance(data, dict):
        raise ValueError('Body must be a JSON object.')
    return data


def _small_int(value, default=0, low=0, high=10_000):
    try:
        return max(low, min(int(value), high))
    except (TypeError, ValueError):
        return default


def _client(request, data):
    """Hints the page sends with a save (for the quest log and achievements).

    Only these three are accepted from a browser. Internal flags such as `seed` (demo data)
    or `nested` can only be set by server code, never by a request.
    """
    raw = data.get('_client') if isinstance(data.get('_client'), dict) else {}
    return {
        'attempt_errors': _small_int(raw.get('attempt_errors')),
        'tutorial': raw.get('tutorial') is True,
        'imported': raw.get('imported') is True,
        'session': request.session.session_key if hasattr(request, 'session') else None,
    }


def count(name):
    model = registry.model_for(name)
    try:
        return model.objects.count() if model else 0
    except Exception:  # table missing (migrations not applied yet)
        return 0


def field_meta(spec):
    out = {k: spec.get(k) for k in ('ocsf', 'field', 'kind', 'caption', 'description', 'requirement',
                                    'group', 'type', 'base_type', 'is_array', 'sibling', 'profile',
                                    'regex', 'max_len', 'range', 'deprecated', 'schema_conflict',
                                    'out_of_scope_object') if spec.get(k) is not None}
    if spec['kind'] in ('object', 'object_array'):
        out['target'] = spec['family'].split(':', 1)[1]
        target = registry.entity(out['target'])
        out['target_caption'] = target['caption'] if target else out['target']
    if spec.get('enum'):
        out['choices'] = [{'value': int(k) if spec['family'] == 'int' else k, 'label': v['caption'],
                           'description': v.get('description', '')} for k, v in spec['enum'].items()]
    out['derived'] = spec['ocsf'] in registry.DERIVED_FIELDS
    return out


def entity_summary(ent, with_count=True):
    out = {k: ent.get(k) for k in ('name', 'kind', 'caption', 'description', 'model', 'table',
                                    'category', 'class_uid', 'deprecated')}
    out['friendly_kind'] = 'Log' if ent['kind'] == 'event' else 'Component'
    out['field_count'] = len(ent['fields'])
    out['required'] = [f['ocsf'] for f in ent['fields'].values()
                       if f['requirement'] == 'required' and not f.get('deprecated')]
    if with_count:
        out['count'] = count(ent['name'])
    return out


def db_status():
    try:
        with connection.cursor() as cur:
            cur.execute('SELECT 1')
        return 'online'
    except Exception:
        return 'offline'


def meta(request):
    info = registry.info()
    ents = registry.entities()
    counts = {e['name']: count(e['name']) for e in ents}
    return JsonResponse({
        'ok': True,
        'ocsf_version': info.get('ocsf_version'),
        'pinned_version': settings.OCSF_VERSION,
        'classes': info.get('classes', []),
        'profiles': info.get('profiles', []),
        'depth': info.get('depth'),
        'database': db_status(),
        'engine': connection.vendor,
        'entities': len(ents),
        'logs': sum(1 for e in ents if e['kind'] == 'event'),
        'components': sum(1 for e in ents if e['kind'] == 'object'),
        'total_entries': sum(counts.values()),
        'log_entries': sum(counts[e['name']] for e in ents if e['kind'] == 'event'),
    })


def categories(request):
    info = registry.info()
    out = []
    for name, cat in info.get('categories', {}).items():
        logs = [e for e in registry.entities('event') if e.get('category') == name]
        out.append({'name': name, **cat, 'logs': [entity_summary(e) for e in logs],
                    'count': sum(count(e['name']) for e in logs)})
    return JsonResponse({'ok': True, 'categories': out})


def entity_list(request):
    kind = request.GET.get('kind')
    kind = {'log': 'event', 'logs': 'event', 'component': 'object', 'components': 'object'}.get(kind, kind)
    return JsonResponse({'ok': True, 'ocsf_version': registry.info().get('ocsf_version'),
                         'entities': [entity_summary(e) for e in registry.entities(kind)]})


def entity_detail(request, name):
    ent = registry.entity(name)
    if not ent:
        return _err(f'Unknown entity "{name}"', 404)
    return JsonResponse({'ok': True, **entity_summary(ent), 'lineage': ent.get('lineage', []),
                         'constraints': ent.get('constraints', {}),
                         'fields': [field_meta(f) for f in registry.ordered_fields(ent)]})


@require_http_methods(['POST'])
def entity_validate(request, name):
    if not registry.entity(name):
        return _err(f'Unknown entity "{name}"', 404)
    try:
        data = _body(request)
    except ValueError as exc:
        return _err(str(exc))
    data, issues = records.check(name, data)
    return JsonResponse({'ok': not validation.errors(issues), 'issues': issues,
                         'integrity': validation.integrity(name, data), 'derived': _jsonable(data)})


def _jsonable(data):
    return json.loads(json.dumps(data, default=str))


def _record_json(name, obj):
    return {'id': obj.pk, 'label': str(obj), 'values': _jsonable(obj.ocsf_values(include_m2m=True)),
            'created_at': obj.ocsf_created_at.isoformat(), 'updated_at': obj.ocsf_updated_at.isoformat()}


@require_http_methods(['GET', 'POST'])
def record_list(request, name):
    model = registry.model_for(name)
    ent = registry.entity(name)
    if not model:
        return _err(f'Unknown entity "{name}"', 404)
    if request.method == 'POST':
        try:
            data = _body(request)
            obj, issues = records.save_record(name, data, client=_client(request, data))
        except ValueError as exc:
            return _err(str(exc))
        except records.RecordError as exc:
            return _err('Validation failed', 400, issues=exc.issues)
        return JsonResponse({'ok': True, 'id': obj.pk, 'label': str(obj),
                             'warnings': validation.warnings(issues)}, status=201)
    qs = model.objects.order_by('-pk')
    q = (request.GET.get('q') or '').strip()[:200]
    if q:
        cond = Q(pk=int(q)) if q.isdigit() and len(q) < 19 else Q()
        for spec in ent['fields'].values():
            if spec['kind'] == 'primitive' and spec['family'] == 'str':
                cond |= Q(**{spec['field'] + '__icontains': q})
        qs = qs.filter(cond)
    limit = _small_int(request.GET.get('limit'), default=50, low=1, high=500)
    items = [{'id': o.pk, 'label': str(o)} for o in qs[:limit]]
    return JsonResponse({'ok': True, 'count': qs.count(), 'results': items})


@require_http_methods(['GET', 'PUT', 'PATCH', 'DELETE'])
def record_detail(request, name, pk):
    model = registry.model_for(name)
    if not model:
        return _err(f'Unknown entity "{name}"', 404)
    obj = model.objects.filter(pk=pk).first()
    if obj is None:
        return _err(f'{name} #{pk} not found', 404)
    if request.method == 'GET':
        if request.GET.get('format') == 'ocsf':
            return JsonResponse(_jsonable(records.export(obj)))
        return JsonResponse({'ok': True, **_record_json(name, obj)})
    if request.method == 'DELETE':
        try:
            records.delete_record(name, obj, client={})
        except ProtectedError as exc:
            return _err(exc.args[0], 409)
        return JsonResponse({'ok': True})
    try:
        data = _body(request)
        obj, issues = records.save_record(name, data, instance=obj, client=_client(request, data))
    except ValueError as exc:
        return _err(str(exc))
    except records.RecordError as exc:
        return _err('Validation failed', 400, issues=exc.issues)
    return JsonResponse({'ok': True, 'id': obj.pk, 'label': str(obj), 'warnings': validation.warnings(issues)})


def graph(request):
    nodes, edges = [], []
    for ent in registry.entities():
        nodes.append({'id': ent['name'], 'label': ent['caption'], 'kind': ent['kind'],
                      'depth': 0 if ent['kind'] == 'event' else ent.get('depth'),
                      'count': count(ent['name'])})
        for spec in ent['fields'].values():
            if spec['kind'] in ('object', 'object_array') and not spec.get('deprecated'):
                target = spec['family'].split(':', 1)[1]
                edges.append({'id': f'{ent["name"]}.{spec["ocsf"]}', 'source': ent['name'], 'target': target,
                              'label': spec['ocsf'], 'many': spec['kind'] == 'object_array',
                              'required': spec['requirement'] == 'required'})
    return JsonResponse({'ok': True, 'nodes': nodes, 'edges': edges})
