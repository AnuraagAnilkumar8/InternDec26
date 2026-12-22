from django.urls import path

from . import api

app_name = 'ocsf_api'

urlpatterns = [
    path('meta/', api.meta, name='meta'),
    path('categories/', api.categories, name='categories'),
    path('entities/', api.entity_list, name='entities'),
    path('entities/<str:name>/', api.entity_detail, name='entity'),
    path('entities/<str:name>/validate/', api.entity_validate, name='validate'),
    path('entities/<str:name>/records/', api.record_list, name='records'),
    path('entities/<str:name>/records/<int:pk>/', api.record_detail, name='record'),
    path('graph/', api.graph, name='graph'),
]
