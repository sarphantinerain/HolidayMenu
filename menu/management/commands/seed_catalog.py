from django.core.management.base import BaseCommand
from django.db import transaction

from menu.models import Dish, DishIngredient, Ingredient
from services.starter_catalog import INGREDIENT_UNITS, STARTER_RECIPES


class Command(BaseCommand):
    help = 'Добавляет стартовые рецепты с фотографиями.'

    def add_arguments(self, parser):
        parser.add_argument('--if-empty', action='store_true', help='Заполнить только пустой каталог.')

    @transaction.atomic
    def handle(self, *args, **options):
        if options['if_empty'] and Dish.objects.exists():
            return

        by_name = {}
        for ingredient in Ingredient.objects.all():
            by_name.setdefault(ingredient.name.casefold(), ingredient)

        added = 0
        for recipe in STARTER_RECIPES:
            if (
                Dish.objects.filter(photo_key=recipe.photo_key).exists()
                or Dish.objects.filter(name=recipe.name, category=recipe.category).exists()
            ):
                continue

            conflict = next((
                name for name, _ in recipe.ingredients
                if name.casefold() in by_name
                and by_name[name.casefold()].unit != INGREDIENT_UNITS.get(name, Ingredient.Unit.GRAM)
            ), None)
            if conflict:
                self.stderr.write(f'Пропущено «{recipe.name}»: другая единица для «{conflict}».')
                continue

            dish = Dish.objects.create(
                name=recipe.name, category=recipe.category, description=recipe.description,
                instructions=recipe.instructions, servings=recipe.servings, photo_key=recipe.photo_key,
            )
            for name, quantity in recipe.ingredients:
                key = name.casefold()
                if key not in by_name:
                    by_name[key] = Ingredient.objects.create(
                        name=name, unit=INGREDIENT_UNITS.get(name, Ingredient.Unit.GRAM)
                    )
                DishIngredient.objects.create(dish=dish, ingredient=by_name[key], quantity=quantity)
            added += 1

        self.stdout.write(f'Добавлено стартовых рецептов: {added}.')
