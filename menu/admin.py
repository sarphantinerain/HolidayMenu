from django.contrib import admin

from .models import Dish, DishIngredient, Event, Guest, GuestPreference, Ingredient


class DishIngredientInline(admin.TabularInline):
    model = DishIngredient
    autocomplete_fields = ['ingredient']
    extra = 1


class GuestPreferenceInline(admin.TabularInline):
    model = GuestPreference
    autocomplete_fields = ['ingredient']
    extra = 1


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    list_display = ['name', 'unit']
    search_fields = ['name']


@admin.register(Dish)
class DishAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'servings']
    list_filter = ['category']
    search_fields = ['name']
    exclude = ['photo_key']
    inlines = [DishIngredientInline]


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ['name', 'date', 'owner']
    list_select_related = ['owner']
    search_fields = ['name']


@admin.register(Guest)
class GuestAdmin(admin.ModelAdmin):
    list_display = ['name', 'event']
    list_select_related = ['event']
    autocomplete_fields = ['event']
    search_fields = ['name', 'event__name']
    inlines = [GuestPreferenceInline]
