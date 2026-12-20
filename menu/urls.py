from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from django.views.generic import TemplateView

from . import views
from .forms import SignInForm

app_name = 'menu'

urlpatterns = [
    path('', TemplateView.as_view(template_name='menu/home.html'), name='home'),
    path('telegram/', TemplateView.as_view(
        template_name='menu/home.html', extra_context={'telegram_launch': True}
    ), name='telegram'),
    path('register/', views.register, name='register'),
    path('login/', LoginView.as_view(
        template_name='menu/login.html', authentication_form=SignInForm
    ), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('events/<int:event_pk>/guests/<int:pk>/delete/', views.delete_guest, name='guest-delete'),
    path('events/<int:pk>/statistics/favorites.png', views.favorite_chart, name='favorite-chart'),
    path('dishes/online/', views.online_recipe, name='online-recipe'),
    path('events/new/', views.create_event, name='event-create'),
    path('events/<int:pk>/', views.event_menu, name='event-detail'),
    path('events/<int:pk>/menu/', views.event_menu, name='event-menu'),
    path('events/<int:pk>/menu/auto/', views.auto_menu, name='auto-menu'),
    path('events/<int:pk>/menu/choose/<slug:category>/', views.choose_event_dishes, name='event-menu-choose'),
    path('events/<int:pk>/guests/', views.event_guests, name='event-guests'),
    path('events/<int:pk>/shopping/', views.event_shopping, name='event-shopping'),
    path('events/<int:pk>/statistics/', views.event_statistics, name='event-statistics'),
    path('events/<int:pk>/statistics/chart.png', views.event_statistics_chart, name='event-statistics-chart'),
    path('events/<int:event_pk>/guests/<int:pk>/', views.guest_detail, name='guest-detail'),
    path(
        'events/<int:event_pk>/guests/<int:pk>/preferences/<int:preference_pk>/remove/',
        views.remove_guest_preference, name='guest-preference-remove',
    ),
    path('dishes/', views.catalog, name='catalog'),
    path('dishes/<int:pk>/', views.dish_detail, name='dish-detail'),
]
