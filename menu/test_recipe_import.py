import json
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from .models import Dish, Ingredient


class RecipeImportTests(TestCase):
    source_url = 'https://example.com/recipes/apple-salad'

    def run_import(self, *, canonical=True, options=None, **fields):
        recipe = {
            '@type': ['Recipe'],
            'name': 'Яблочный салат',
            'description': 'Салат для праздничного стола.',
            'recipeYield': ['4 порции', '4'],
            'recipeIngredient': ['0,2 кг яблоко', 'Яблоко — 30 г', '2 шт. яйца', '0,05 л масло'],
            'recipeInstructions': [
                {'@type': 'HowToStep', 'text': '<p>Нарежьте яблоко.</p>'},
                {'@type': 'HowToSection', 'itemListElement': [
                    {'@type': 'HowToStep', 'text': 'Смешайте ингредиенты.'}
                ]},
            ],
        }
        recipe.update(fields)
        document = {'@graph': [{'@type': 'WebPage'}, recipe]}
        source_link = f'<link rel="canonical" href="{self.source_url}">' if canonical else ''
        html = (
            '<html><head><meta charset="utf-8">' + source_link
            + '<script type="application/ld+json">{"broken":</script>'
            + '<script type="application/ld+json">' + json.dumps(document, ensure_ascii=False)
            + '</script></head></html>'
        )
        output = StringIO()
        with patch('pathlib.Path.read_bytes', return_value=html.encode()):
            call_command('import_recipe', 'recipe.html', category='salad', stdout=output, **(options or {}))
        return output.getvalue()

    def test_import_publishes_recipe_and_reuses_catalog_ingredient(self):
        apple = Ingredient.objects.create(name='Яблоко', unit=Ingredient.Unit.GRAM)

        self.assertIn('Импортировано', self.run_import())

        dish = Dish.objects.get(source_url=self.source_url)
        self.assertEqual(dish.servings, 4)
        self.assertEqual(dish.instructions, 'Нарежьте яблоко.\n\nСмешайте ингредиенты.')
        self.assertEqual(dish.ingredient_amounts.get(ingredient=apple).quantity, Decimal('230'))
        self.assertEqual(
            dish.ingredient_amounts.get(ingredient__name='масло').quantity, Decimal('50')
        )
        self.assertEqual(Ingredient.objects.count(), 3)
        response = self.client.get(reverse('menu:dish-detail', args=[dish.pk]))
        self.assertContains(response, self.source_url)
        self.assertContains(response, '230 г')

    def test_repeat_import_leaves_existing_dish_intact(self):
        self.run_import()
        self.assertIn('уже в каталоге', self.run_import(name='Другое название'))
        self.assertEqual(Dish.objects.get().name, 'Яблочный салат')

    def test_import_accepts_explicit_servings_and_source(self):
        self.run_import(
            canonical=False, options={'source_url': self.source_url, 'servings': 6},
            recipeYield='4–6 порций',
        )
        self.assertEqual(Dish.objects.get().servings, 6)

    def test_unquantified_ingredient_does_not_import_incomplete_recipe(self):
        with self.assertRaisesMessage(CommandError, 'соль по вкусу'):
            self.run_import(recipeIngredient=['100 г яблоко', 'соль по вкусу'])

        self.assertFalse(Dish.objects.exists())
        self.assertFalse(Ingredient.objects.exists())

    def test_unit_conflict_rolls_back_dish_and_new_ingredients(self):
        Ingredient.objects.create(name='Соль', unit=Ingredient.Unit.GRAM)
        with self.assertRaisesMessage(CommandError, 'не совпадает с единицей каталога'):
            self.run_import(recipeIngredient=['100 г яблоко', '5 мл соль'])

        self.assertFalse(Dish.objects.exists())
        self.assertEqual(list(Ingredient.objects.values_list('name', flat=True)), ['Соль'])

    def test_invalid_serving_count_reports_a_command_error(self):
        with self.assertRaises(CommandError):
            self.run_import(options={'servings': -1})
        self.assertFalse(Dish.objects.exists())
