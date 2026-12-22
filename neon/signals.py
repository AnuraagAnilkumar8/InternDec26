"""Listen to the backend's record_changed signal and feed the quest log."""
from django.dispatch import receiver

from ocsf import validation
from ocsf.records import record_changed

from . import achievements
from .models import Activity


@receiver(record_changed)
def log_record_change(sender, entity, instance, action, client=None, issues=None, **kw):
    client = client or {}
    if client.get('nested'):
        return  # parts created while importing a nested event are logged with their parent
    if client.get('seed') and action == 'delete':
        # seed_demo --clear: remove the demo's own quest-log lines instead of logging deletes.
        Activity.objects.filter(demo=True, entity=entity, record_id=kw.get('pk', instance.pk)).delete()
        return
    kind = action
    linked = False
    if action != 'delete':
        ent = instance.ocsf_entity()
        for spec in ent['fields'].values():
            if spec['kind'] == 'object' and getattr(instance, spec['field'] + '_id'):
                linked = True
                break
    act = Activity.objects.create(
        kind=kind, entity=entity,
        record_id=kw.get('pk', instance.pk),
        label=(kw.get('label') or str(instance))[:200],
        errors=int(client.get('attempt_errors') or 0),
        warnings=len(validation.warnings(issues or [])),
        linked=linked,
        demo=bool(client.get('seed')),
    )
    if client.get('seed'):
        when = client.get('when')
        if when:  # demo entries appear in the feed at their event time, not all at once
            Activity.objects.filter(pk=act.pk).update(created_at=when)
        return  # demo data never triggers achievements
    if client.get('tutorial') and action == 'create':
        Activity.objects.create(kind='tutorial', entity=entity, record_id=instance.pk, label='Guided first record finished')
    if client.get('imported') and action == 'create':
        Activity.objects.create(kind='import', entity=entity, record_id=instance.pk, label=str(instance)[:200])
    achievements.evaluate()
