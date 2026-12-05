from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('applications.urls')),
    path('accounts/', include('accounts.urls')),
    path('api/', include('applications.api_urls')),
]
