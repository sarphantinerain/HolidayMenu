from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import ceil

from menu.models import Dish, DishIngredient, Ingredient


@dataclass(frozen=True)
class ShoppingItem:
    ingredient: Ingredient
    quantity: Decimal


def build_shopping_list(dishes: Iterable[Dish], servings: int) -> list[ShoppingItem]:
    if servings < 1:
        return []

    servings_by_dish = {dish.pk: dish.servings for dish in dishes}
    recipe_amounts = DishIngredient.objects.filter(
        dish_id__in=servings_by_dish
    ).select_related('ingredient')
    totals: dict[Ingredient, Fraction] = defaultdict(Fraction)
    for amount in recipe_amounts:
        recipe_servings = servings_by_dish[amount.dish_id]
        totals[amount.ingredient] += Fraction(amount.quantity) * servings / recipe_servings

    items = []
    for ingredient, total in totals.items():
        scale = 1 if ingredient.unit == Ingredient.Unit.PIECE else 1000
        quantity = Decimal(ceil(total * scale)) / scale
        items.append(ShoppingItem(ingredient, quantity))
    return items
