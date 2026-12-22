"""Achievement rules. Each rule reads the quest log; nothing is stored except the unlock."""
from dataclasses import dataclass
from typing import Callable

from ocsf import registry

from .models import AchievementUnlock, Activity


@dataclass
class Achievement:
    key: str
    title: str
    description: str
    icon: str
    goal: int
    progress: Callable[[], int]


def _player():
    """Activity the user caused. Demo data from seed_demo never counts toward achievements."""
    return Activity.objects.filter(demo=False)


def _clean_streak():
    """Longest run of saves with zero errors. A blocked save (or a save that needed retries) resets it."""
    best = run = 0
    rows = _player().filter(kind__in=('create', 'update', 'fail')).order_by('created_at', 'pk').values_list('kind', 'errors')
    for kind, errors in rows:
        if kind == 'fail' or errors:
            run = 0
        else:
            run += 1
            best = max(best, run)
    return best


def _visited_logs():
    logs = {e['name'] for e in registry.entities('event')}
    seen = set(_player().filter(kind='visit', entity__in=logs).values_list('entity', flat=True))
    return len(seen)


def _components_used():
    comps = {e['name'] for e in registry.entities('object')}
    return _player().filter(kind='create', entity__in=comps).values('entity').distinct().count()


ACHIEVEMENTS = [
    Achievement('first_entry', 'First entry', 'Save your first entry of any kind.', 'spark', 1,
                lambda: min(1, _player().filter(kind='create').count())),
    Achievement('mission_zero', 'Mission 0 cleared', 'Finish the guided tutorial mission.', 'flag', 1,
                lambda: min(1, _player().filter(kind='tutorial').count())),
    Achievement('scout', 'Scout', 'Open the entry lists of 10 different Log types.', 'compass',
                min(10, max(1, len(registry.entities('event')))), _visited_logs),
    Achievement('explorer', 'Explored every Log', 'Open the entry list of every Log type. The long haul.', 'compass',
                max(1, len(registry.entities('event'))), _visited_logs),
    Achievement('flawless', '10 saves with zero errors', 'Save 10 entries in a row without a single blocked attempt.',
                'shield', 10, _clean_streak),
    Achievement('linked', 'Linked up', 'Save an entry that links to another Component.', 'link', 1,
                lambda: min(1, _player().filter(kind__in=('create', 'update'), linked=True).count())),
    Achievement('spotless', 'Spotless', 'Save an entry with no warnings at all.', 'star', 1,
                lambda: min(1, _player().filter(kind__in=('create', 'update'), warnings=0).count())),
    Achievement('cartographer', 'Cartographer', 'Open the relationship map.', 'map', 1,
                lambda: min(1, _player().filter(kind='map').count())),
    Achievement('collector', 'Collector', 'Create entries in 5 different Components.', 'grid', 5, _components_used),
    Achievement('courier', 'Data courier', 'Import a full OCSF JSON event.', 'download', 1,
                lambda: min(1, _player().filter(kind='import').count())),
]
BY_KEY = {a.key: a for a in ACHIEVEMENTS}


def evaluate():
    """Unlock anything newly earned. Returns the newly unlocked achievements."""
    unlocked = set(AchievementUnlock.objects.values_list('key', flat=True))
    new = []
    for ach in ACHIEVEMENTS:
        if ach.key not in unlocked and ach.progress() >= ach.goal:
            AchievementUnlock.objects.get_or_create(key=ach.key)
            Activity.objects.create(kind='achievement', label=ach.title)
            new.append(ach)
    return new


def status():
    unlocked = {u.key: u for u in AchievementUnlock.objects.all()}
    out = []
    for ach in ACHIEVEMENTS:
        prog = min(ach.progress(), ach.goal)
        out.append({'key': ach.key, 'title': ach.title, 'description': ach.description, 'icon': ach.icon,
                    'goal': ach.goal, 'progress': prog, 'percent': round(prog * 100 / ach.goal),
                    'unlocked': ach.key in unlocked,
                    'unlocked_at': unlocked[ach.key].unlocked_at if ach.key in unlocked else None})
    return out
