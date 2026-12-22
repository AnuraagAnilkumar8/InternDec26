from django.urls import path, re_path

from django.contrib.auth.views import LogoutView

from . import auth_views, views

app_name = 'neon'

urlpatterns = [
    path('', views.home, name='boot'),
    path('signin/', auth_views.login_view, name='login'),
    path('signin/setup/', auth_views.setup, name='setup'),
    path('signout/', LogoutView.as_view(), name='logout'),
    path('hud-api/progress/seen/', views.progress_seen, name='progress_seen'),
    path('city/', views.home, name='city'),  # old address of the front page
    path('home-classic/', views.home_classic, name='home_classic'),  # backup of the previous front page
    path('hud/', views.hud, name='hud'),
    path('map/', views.relationship_map, name='map'),
    path('quests/', views.quests, name='quests'),
    path('achievements/', views.achievements_view, name='achievements'),
    path('entry/<str:name>/new/', views.mission, name='mission_new'),
    path('entry/<str:name>/<int:pk>/', views.entry_detail, name='entry_detail'),
    path('entry/<str:name>/<int:pk>/edit/', views.mission, name='mission_edit'),
    path('entry/<str:name>/<int:pk>/delete/', views.entry_delete, name='entry_delete'),
    path('hud-api/track/', views.track, name='track'),
    path('hud-api/progress/', views.progress, name='progress'),
    path('hud-api/links/<str:name>/', views.links, name='links'),
    path('hud-api/category/<str:name>/', views.category_latest, name='category_latest'),
    path('hud-api/read-log/', views.read_log, name='read_log'),
    path('hud-api/feed/', views.feed, name='feed'),
    re_path(r'^(?P<section>logs|components)/$', views.entity_index, name='entity_index'),
    re_path(r'^(?P<section>logs|components)/(?P<name>[a-z0-9_]+)/$', views.entity_list, name='entity_list'),
]
