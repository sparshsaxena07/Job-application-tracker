from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from .api_views import ApplicationViewSet, RegisterAPIView

router = DefaultRouter()
router.register('applications', ApplicationViewSet, basename='api-application')

urlpatterns = [
    path('auth/register/', RegisterAPIView.as_view(), name='api-register'),
    path('auth/token/', obtain_auth_token, name='api-token'),
    path('', include(router.urls)),
]
