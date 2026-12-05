from django.urls import path

from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('create/', views.create_application, name='create_application'),
    path('applications/<int:pk>/', views.application_detail, name='application_detail'),
    path('edit/<int:pk>/', views.edit_application, name='edit_application'),
    path('delete/<int:pk>/', views.delete_application, name='delete_application'),
    path('import/', views.import_applications_csv_view, name='import_applications'),
    path('export/', views.export_applications_csv_view, name='export_applications'),
]
