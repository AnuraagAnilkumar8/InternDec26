"""Generic admin: every generated model is registered from the ledger, nothing per entity."""
from django import forms
from django.contrib import admin
from django.db import models

from . import registry


def _admin_for(ent):
    fields = registry.ordered_fields(ent)
    scalar = [f for f in fields if f['kind'] in ('primitive', 'enum') and not f.get('deprecated')]
    list_display = ['__str__'] + [f['field'] for f in scalar[:4]] + ['ocsf_updated_at']
    search = [f['field'] for f in scalar if f['family'] == 'str'][:6]
    m2m = [f['field'] for f in fields if f['kind'] == 'object_array']
    fks = [f['field'] for f in fields if f['kind'] == 'object']
    groups = {'required': [], 'recommended': [], 'optional': [], 'deprecated': []}
    for f in fields:
        key = 'deprecated' if f.get('deprecated') else f['requirement']
        groups[key].append(f['field'])
    fieldsets = [(label.capitalize(), {'fields': names, **({'classes': ['collapse']} if label in ('optional', 'deprecated') else {})})
                 for label, names in groups.items() if names]
    attrs = {
        'list_display': list_display,
        'search_fields': search,
        'filter_horizontal': m2m,
        'raw_id_fields': fks,
        'fieldsets': fieldsets,
        'readonly_fields': (),
        'formfield_overrides': {models.TextField: {'widget': forms.TextInput(attrs={'size': 60})}},
        '__doc__': ent['description'],
    }
    return type(f'{ent["model"]}Admin', (admin.ModelAdmin,), attrs)


for _ent in registry.ledger().values():
    _model = registry.model_for(_ent['name'])
    if _model is not None and not admin.site.is_registered(_model):
        admin.site.register(_model, _admin_for(_ent))

admin.site.site_header = f'OCSF {registry.info().get("ocsf_version", "")} admin'
admin.site.site_title = 'OCSF admin'
