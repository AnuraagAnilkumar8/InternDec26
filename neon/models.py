"""Frontend-only state: the quest log and unlocked achievements (not OCSF data)."""
from django.db import models


class Activity(models.Model):
    KINDS = [
        ('create', 'Created'), ('update', 'Updated'), ('delete', 'Deleted'),
        ('fail', 'Save blocked'), ('visit', 'Visited'), ('achievement', 'Achievement'),
        ('tutorial', 'Tutorial'), ('map', 'Map opened'), ('import', 'Imported'),
    ]
    kind = models.CharField(max_length=20, choices=KINDS)
    entity = models.CharField(max_length=80, blank=True)
    record_id = models.BigIntegerField(null=True, blank=True)
    label = models.CharField(max_length=200, blank=True)
    errors = models.IntegerField(default=0)
    warnings = models.IntegerField(default=0)
    linked = models.BooleanField(default=False)
    demo = models.BooleanField(default=False, help_text='Created by seed_demo; ignored by achievements.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'neon_activity'
        ordering = ['-created_at', '-pk']
        verbose_name_plural = 'activities'

    def __str__(self):
        return f'{self.get_kind_display()} {self.entity} {self.label}'.strip()


class AchievementUnlock(models.Model):
    key = models.CharField(max_length=40, unique=True)
    unlocked_at = models.DateTimeField(auto_now_add=True)
    seen = models.BooleanField(default=False)

    class Meta:
        db_table = 'neon_achievement'
        ordering = ['-unlocked_at']

    def __str__(self):
        return self.key
