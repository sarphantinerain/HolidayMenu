from collections import defaultdict
from dataclasses import dataclass

from django.db.models import Count, Prefetch, Q, QuerySet

from menu.models import Dish, Event, GuestPreference, Ingredient


@dataclass(frozen=True)
class DishOption:
    dish: Dish
    votes: int
    likes: int
    dislikes: int
    excluded_ingredients: tuple[str, ...]
    has_ingredients: bool

    @property
    def recommendable(self) -> bool:
        return self.has_ingredients and not self.excluded_ingredients

    @property
    def rank(self) -> tuple[int, int, int]:
        return self.votes, self.likes - self.dislikes, -self.dislikes


def score_dishes(event: Event, dishes: QuerySet[Dish]) -> list[DishOption]:
    dishes = dishes.annotate(
        votes=Count('fans', filter=Q(fans__event=event), distinct=True)
    ).order_by('name', 'pk').prefetch_related(
        Prefetch('ingredients', queryset=Ingredient.objects.only('pk', 'name'))
    )
    if not dishes:
        return []

    likes_by_ingredient = defaultdict(set)
    dislikes_by_ingredient = defaultdict(set)
    excluded_ingredients = set()
    preferences = GuestPreference.objects.filter(guest__event=event).values_list(
        'guest_id', 'ingredient_id', 'kind'
    ).order_by()
    for guest_id, ingredient_id, kind in preferences:
        if kind == GuestPreference.Kind.EXCLUDES:
            excluded_ingredients.add(ingredient_id)
        elif kind == GuestPreference.Kind.LIKES:
            likes_by_ingredient[ingredient_id].add(guest_id)
        elif kind == GuestPreference.Kind.DISLIKES:
            dislikes_by_ingredient[ingredient_id].add(guest_id)

    options = []
    for dish in dishes:
        ingredients = list(dish.ingredients.all())
        guests_who_like = set()
        guests_who_dislike = set()
        for ingredient in ingredients:
            guests_who_like.update(likes_by_ingredient.get(ingredient.pk, ()))
            guests_who_dislike.update(dislikes_by_ingredient.get(ingredient.pk, ()))

        options.append(DishOption(
            dish,
            dish.votes,
            len(guests_who_like),
            len(guests_who_dislike),
            tuple(item.name for item in ingredients if item.pk in excluded_ingredients),
            bool(ingredients),
        ))
    return options


def group_menu_options(options: list[DishOption]) -> list[tuple[str, list[DishOption]]]:
    by_category = defaultdict(list)
    for option in options:
        by_category[option.dish.category].append(option)

    return [
        (category.label, sorted(
            by_category[category], key=lambda option: (option.recommendable, option.rank), reverse=True
        ))
        for category in Dish.Category if category in by_category
    ]
