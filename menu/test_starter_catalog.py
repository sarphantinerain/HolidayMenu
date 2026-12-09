from io import StringIO

from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Dish


class StarterCatalogTests(TestCase):
    def test_seeds_alternatives_with_photos_and_preserves_existing_recipes(self):
        output = StringIO()
        call_command('seed_catalog', stdout=output)
        self.assertEqual(Dish.objects.count(), 24)
        for category in Dish.Category:
            self.assertEqual(Dish.objects.filter(category=category).count(), 4)

        dish = Dish.objects.get(photo_key='bruschetta')
        self.assertTrue(dish.instructions)
        self.assertTrue(dish.ingredient_amounts.exists())
        catalog = self.client.get(reverse('menu:catalog'), {'category': Dish.Category.APPETIZER})
        self.assertContains(catalog, 'src="/static/menu/dishes/bruschetta.webp"')
        detail = self.client.get(reverse('menu:dish-detail', args=[dish.pk]))
        self.assertContains(detail, 'src="/static/menu/dishes/bruschetta.webp"')
        for key in Dish.objects.values_list('photo_key', flat=True):
            self.assertIsNotNone(finders.find(f'menu/dishes/{key}.webp'))

        Dish.objects.filter(pk=dish.pk).update(name='Моя брускетта')
        call_command('seed_catalog', stdout=output)
        self.assertEqual(Dish.objects.count(), 24)
        dish.refresh_from_db()
        self.assertEqual(dish.name, 'Моя брускетта')
