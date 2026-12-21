from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from services.online_recipes import find_recipes, recipe_url
from services.recipe_import import ImportedRecipe, RecipeImportError, read_ingredient, store_recipe
from services.menu_selection import group_menu_options, score_dishes
from services.preference_statistics import (
    CHART_INGREDIENT_LIMIT,
    analyze_preferences, favorite_counts, render_favorites,
    render_preference_chart,
)
from services.shopping_list import build_shopping_list

from .forms import (
    EventForm, EventMenuForm, FavoritesForm, GuestCountForm, GuestForm,
    GuestPreferenceForm, RecipeReviewForm, RecipeSearchForm, RegistrationForm,
)
from .models import Dish, Guest, GuestPreference, Ingredient


@require_http_methods(['GET', 'HEAD', 'POST'])
def register(request):
    if request.user.is_authenticated:
        return redirect('menu:dashboard')

    form = RegistrationForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Аккаунт создан. Войдите с вашим именем пользователя и паролем.')
        return redirect('menu:login')

    return render(request, 'menu/register.html', {'form': form})


@login_required
def dashboard(request):
    return render(request, 'menu/dashboard.html', {'events': request.user.events.all()})


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def create_event(request):
    form = EventForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        event = form.save(commit=False)
        event.owner = request.user
        event.save()
        return redirect('menu:event-detail', pk=event.pk)

    return render(request, 'menu/event_form.html', {'form': form})


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def event_guests(request, pk):
    event = get_object_or_404(request.user.events, pk=pk)
    changing_count = request.POST.get('action') == 'count'
    count_form = GuestCountForm(
        request.POST if changing_count else None, instance=event,
        initial={'guest_count': event.party_size if event.guest_count else None},
    )
    if changing_count and count_form.is_valid():
        count_form.save()
        messages.success(request, 'Количество гостей обновлено.')
        return redirect('menu:event-guests', pk=pk)
    form = GuestForm(request.POST if request.method == 'POST' and not changing_count else None)
    if request.method == 'POST' and form.is_valid():
        guest = form.save(commit=False)
        guest.event = event
        guest.save()
        messages.success(request, 'Гость добавлен. Предпочтения можно указать в списке гостей.')
        return redirect('menu:event-guests', pk=pk)

    return render(request, 'menu/event_guests.html', {
        'event': event,
        'stage': 'guests',
        'guests': event.guests.prefetch_related('favorite_dishes'),
        'count_form': count_form,
        'form': form,
    })


@login_required
@require_safe
def event_menu(request, pk):
    event = get_object_or_404(request.user.events, pk=pk)
    return render(request, 'menu/event_menu.html', {
        'event': event,
        'menu_categories': group_menu_options(score_dishes(event, event.menu_dishes.all())),
    })


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def auto_menu(request, pk):
    event = get_object_or_404(request.user.events, pk=pk)
    groups = group_menu_options(score_dishes(event, Dish.objects.all()))
    selected = [(label, options[:1]) for label, options in groups if options[0].recommendable]
    skipped = [label for label, options in groups if not options[0].recommendable]
    if request.method == 'POST' and selected:
        event.menu_dishes.set([options[0].dish for _, options in selected])
        messages.success(request, 'Меню сохранено. Список продуктов обновлён.')
        return redirect('menu:event-menu', pk=pk)
    return render(request, 'menu/event_menu.html', {
        'event': event, 'menu_categories': selected, 'preview': True, 'skipped': skipped,
    })


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def choose_event_dishes(request, pk, category):
    event = get_object_or_404(request.user.events, pk=pk)
    try:
        category = Dish.Category(category)
    except ValueError as error:
        raise Http404 from error

    form = EventMenuForm(request.POST if request.method == 'POST' else None, category=category)
    if form.is_bound and form.is_valid():
        selected = list(form.cleaned_data['dishes'])
        with transaction.atomic():
            event.menu_dishes.through.objects.filter(
                event=event, dish__category=category
            ).exclude(dish_id__in=[dish.pk for dish in selected]).delete()
            event.menu_dishes.add(*selected)
        destination = request.POST.get('destination')
        if destination in Dish.Category.values:
            return redirect('menu:event-menu-choose', pk=pk, category=destination)
        messages.success(request, 'Меню сохранено.')
        return redirect('menu:event-menu', pk=pk)

    saved_ids = event.menu_dishes.filter(category=category).values_list('pk', flat=True)
    checked_ids = form['dishes'].value() if form.is_bound else saved_ids
    groups = group_menu_options(score_dishes(event, Dish.objects.filter(category=category)))
    ordered_categories = Dish.Category.values
    next_position = ordered_categories.index(category) + 1
    next_category = ordered_categories[next_position] if next_position < len(ordered_categories) else ''
    return render(request, 'menu/event_menu_choose.html', {
        'event': event,
        'category': category,
        'categories': Dish.Category.choices,
        'next_category': next_category,
        'options': groups[0][1] if groups else [],
        'form': form,
        'checked_ids': {str(value) for value in (checked_ids or ())},
    })


@login_required
@require_safe
def event_shopping(request, pk):
    event = get_object_or_404(request.user.events, pk=pk)
    dishes = list(event.menu_dishes.all())
    guest_count = event.party_size
    return render(request, 'menu/event_shopping.html', {
        'event': event,
        'stage': 'shopping',
        'guest_count': guest_count,
        'dishes': dishes,
        'missing': event.menu_dishes.filter(ingredients__isnull=True),
        'shopping_list': build_shopping_list(dishes, guest_count),
    })


@never_cache
@login_required
@require_safe
def event_statistics(request, pk):
    event = get_object_or_404(request.user.events, pk=pk)
    report = analyze_preferences(event)
    return render(request, 'menu/event_statistics.html', {
        'event': event,
        'stage': 'statistics',
        'report': report,
        'favorites': favorite_counts(event),
        'voters': event.guests.filter(favorite_dishes__isnull=False).distinct().count(),
        'guest_count': event.party_size,
        'chart_limit': CHART_INGREDIENT_LIMIT,
    })


@never_cache
@login_required
@require_safe
def event_statistics_chart(request, pk):
    event = get_object_or_404(request.user.events, pk=pk)
    report = analyze_preferences(event)
    if not report.ingredients:
        raise Http404
    return HttpResponse(render_preference_chart(report.ingredients), content_type='image/png')


@login_required
@require_http_methods(['GET', 'HEAD', 'POST'])
def guest_detail(request, event_pk, pk):
    guest = get_object_or_404(
        Guest.objects.select_related('event'), pk=pk, event_id=event_pk, event__owner=request.user
    )
    editing_favorites = request.POST.get('action') == 'favorites'
    favorites = FavoritesForm(request.POST if editing_favorites else None, instance=guest)
    if editing_favorites and favorites.is_valid():
        favorites.save()
        messages.success(request, 'Любимые блюда сохранены.')
        return redirect('menu:guest-detail', event_pk=event_pk, pk=pk)
    form = GuestPreferenceForm(
        request.POST if request.method == 'POST' and not editing_favorites else None
    )
    if request.method == 'POST' and form.is_valid():
        guest.preferences.update_or_create(
            ingredient=form.cleaned_data['ingredient'],
            defaults={'kind': form.cleaned_data['kind']},
        )
        messages.success(request, 'Предпочтение сохранено.')
        return redirect('menu:guest-detail', event_pk=event_pk, pk=pk)

    return render(request, 'menu/guest_detail.html', {
        'event': guest.event,
        'stage': 'guests',
        'guest': guest,
        'favorites': favorites,
        'preferences': guest.preferences.select_related('ingredient'),
        'has_ingredients': Ingredient.objects.exists(),
        'form': form,
    })


@login_required
@require_POST
def remove_guest_preference(request, event_pk, pk, preference_pk):
    preference = get_object_or_404(
        GuestPreference, pk=preference_pk, guest_id=pk,
        guest__event_id=event_pk, guest__event__owner=request.user,
    )
    preference.delete()
    messages.success(request, 'Предпочтение удалено.')
    return redirect('menu:guest-detail', event_pk=event_pk, pk=pk)


def catalog(request):
    category = request.GET.get('category', '')
    dishes = Dish.objects.all()
    if category in Dish.Category.values:
        dishes = dishes.filter(category=category)
    else:
        category = ''

    return render(request, 'menu/catalog.html', {
        'categories': Dish.Category.choices,
        'selected_category': category,
        'page': Paginator(dishes, 12).get_page(request.GET.get('page')),
    })


def dish_detail(request, pk):
    dish = get_object_or_404(Dish, pk=pk)
    return render(request, 'menu/dish_detail.html', {
        'dish': dish,
        'ingredients': dish.ingredient_amounts.select_related('ingredient'),
    })


@login_required
@require_http_methods(['GET', 'POST'])
def delete_guest(request, event_pk, pk):
    event = get_object_or_404(request.user.events, pk=event_pk)
    guest = get_object_or_404(event.guests, pk=pk)
    if request.method == 'POST':
        guest.delete()
        messages.success(request, 'Гость и его голоса удалены. Сохранённое меню можно подобрать заново.')
        return redirect('menu:event-guests', pk=event_pk)
    return render(request, 'menu/guest_delete.html', {
        'event': event, 'guest': guest, 'stage': 'guests',
    })


@never_cache
@login_required
@require_safe
def favorite_chart(request, pk):
    event = get_object_or_404(request.user.events, pk=pk)
    rows = favorite_counts(event)
    if not rows:
        raise Http404
    return HttpResponse(render_favorites(rows), content_type='image/png')


@login_required
@require_http_methods(['GET', 'POST'])
def online_recipe(request):
    saving = 'save' in request.POST
    allowed = request.user.is_staff and request.user.has_perms([
        'menu.add_dish', 'menu.add_ingredient', 'menu.add_dishingredient',
    ])
    search = RecipeSearchForm(request.POST if request.method == 'POST' and not saving else None)
    results = []
    editor = None
    if saving:
        if not allowed:
            raise PermissionDenied
        editor = RecipeReviewForm(request.POST)
        if editor.is_valid():
            data = editor.cleaned_data
            try:
                draft = ImportedRecipe(
                    name=data['name'], instructions=data['instructions'],
                    description='По материалам Викиучебника (CC BY-SA 4.0). Состав адаптирован.',
                    source_url=recipe_url(data['source_title'], data['variant']), servings=data['servings'],
                    ingredients=[read_ingredient(line) for line in data['ingredients'].splitlines()
                                 if line.strip()],
                )
                dish, created = store_recipe(draft, data['category'])
            except (RecipeImportError, ValidationError) as error:
                editor.add_error(None, ' '.join(error.messages) if isinstance(error, ValidationError) else str(error))
            else:
                messages.success(request, 'Блюдо добавлено.' if created else 'Рецепт уже в каталоге.')
                return redirect('menu:dish-detail', pk=dish.pk)
    elif search.is_bound and search.is_valid():
        title = search.cleaned_data['title']
        try:
            recipes = find_recipes(title)
        except RecipeImportError as error:
            search.add_error('title', str(error))
        else:
            for index, recipe in enumerate(recipes):
                form = RecipeReviewForm(auto_id=f'recipe_{index}_%s', initial={
                    'variant': recipe.variant, 'source_title': recipe.source_title, 'name': recipe.name,
                    'instructions': recipe.instructions,
                    'ingredients': '\n'.join(recipe.ingredients),
                }) if allowed else None
                results.append((recipe, form))
    return render(request, 'menu/online_recipe.html', {
        'search': search, 'editor': editor, 'results': results,
    })
