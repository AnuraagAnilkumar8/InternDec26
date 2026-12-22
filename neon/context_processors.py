from pathlib import Path

from django.conf import settings

from ocsf import api, registry

from .models import AchievementUnlock, Activity


def level_for(xp: int):
    """Level n starts at 50*n*(n-1) XP: 0, 100, 300, 600, 1000..."""
    level = 1
    while 50 * (level + 1) * level <= xp:
        level += 1
    start, nxt = 50 * level * (level - 1), 50 * (level + 1) * level
    return level, round((xp - start) * 100 / (nxt - start)), nxt - xp


STATIC_DIR = Path(__file__).resolve().parent / 'static' / 'neon'


def asset_version():
    """Newest mtime of our CSS/JS, appended to static URLs so browsers never use stale files."""
    files = list(STATIC_DIR.glob('css/*.css')) + list(STATIC_DIR.glob('js/*.js'))
    return str(int(max((f.stat().st_mtime for f in files), default=0)))


def hud_status(request):
    if request.path.startswith(('/api/', '/admin/')):
        return {}
    ents = registry.entities()
    total = sum(api.count(e['name']) for e in ents)
    unlocked = AchievementUnlock.objects.count()
    # Points come from what people did here; loading demo data earns nothing.
    xp = Activity.objects.filter(kind='create', demo=False).count() * 10 + unlocked * 50
    level, pct, to_next = level_for(xp)
    return {'asset_v': asset_version(), 'hud': {
        'db': api.db_status(),
        'version': registry.info().get('ocsf_version') or settings.OCSF_VERSION,
        'total_entries': total,
        'xp': xp, 'level': level, 'level_pct': pct, 'to_next': to_next,
        'achievements': unlocked,
    }}
