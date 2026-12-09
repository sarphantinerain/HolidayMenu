from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from django.views.generic import TemplateView

from . import views

app_name = 'menu'

urlpatterns = [
    path('', TemplateView.as_view(template_name='menu/home.html'), name='home'),
    path('register/', views.register, name='register'),
    path('login/', LoginView.as_view(template_name='menu/login.html'), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
]
