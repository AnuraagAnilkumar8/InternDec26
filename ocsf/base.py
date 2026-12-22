"""Hand-written base classes shared by every generated OCSF model (no per-entity code)."""
from django.core.exceptions import ValidationError
from django.db import models

from . import registry, validation


class OcsfBase(models.Model):
    ocsf_name = ''
    ocsf_created_at = models.DateTimeField(auto_now_add=True)
    ocsf_updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    # -- schema helpers -----------------------------------------------------
    @classmethod
    def ocsf_entity(cls):
        return registry.entity(cls.ocsf_name)

    def ocsf_values(self, include_m2m=False) -> dict:
        """Current values keyed by OCSF attribute name (links as ids)."""
        ent = self.ocsf_entity()
        out = {}
        for name, spec in ent['fields'].items():
            if spec['kind'] == 'object':
                out[name] = getattr(self, spec['field'] + '_id')
            elif spec['kind'] == 'object_array':
                if include_m2m and self.pk:
                    out[name] = list(getattr(self, spec['field']).values_list('pk', flat=True))
            else:
                out[name] = getattr(self, spec['field'])
        return out

    def apply_derived(self):
        ent = self.ocsf_entity()
        data = self.ocsf_values()
        derived = validation.derive(self.ocsf_name, dict(data))
        for name, value in derived.items():
            if data.get(name) != value and name in ent['fields']:
                setattr(self, ent['fields'][name]['field'], value)

    def ocsf_issues(self):
        values = self.ocsf_values(include_m2m=bool(self.pk))
        skip = () if self.pk else tuple(
            n for n, f in self.ocsf_entity()['fields'].items() if f['kind'] == 'object_array')
        return validation.validate(self.ocsf_name, values, check_unknown=False, skip_fields=skip)

    def clean(self):
        super().clean()
        self.apply_derived()
        errs = {}
        ent = self.ocsf_entity()
        for issue in validation.errors(self.ocsf_issues()):
            spec = ent['fields'].get(issue['field'])
            key = spec['field'] if spec else '__all__'
            errs.setdefault(key, []).append(issue['message'])
        if errs:
            raise ValidationError(errs)

    def save(self, *args, **kwargs):
        self.apply_derived()
        super().save(*args, **kwargs)

    def __str__(self):
        return registry.record_label(self)


class OcsfObject(OcsfBase):
    class Meta:
        abstract = True


class OcsfEvent(OcsfBase):
    class Meta:
        abstract = True
