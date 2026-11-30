"""
Main URL configuration for SilatTrack (Absensi Eskul Pencak Silat)
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('apps.core.urls')),
    path('auth/', include('apps.accounts.urls')),
    path('attendance/', include('apps.attendance.urls')),
    path('members/', include('apps.members.urls')),
    path('schedule/', include('apps.schedule.urls')),
]

from django.views.static import serve
from django.views.generic import TemplateView
from django.urls import re_path

urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    path('manifest.json', TemplateView.as_view(template_name='manifest.json', content_type='application/manifest+json'), name='pwa_manifest'),
    path('sw.js', TemplateView.as_view(template_name='sw.js', content_type='application/javascript'), name='pwa_sw'),
]
