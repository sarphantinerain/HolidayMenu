from datetime import date
from io import BytesIO
from unittest.mock import patch

from PIL import Image
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from services.online_recipes import find_recipes, parse_page, parse_variants, recipe_url
from services.recipe_import import RecipeImportError
from .models import Dish, DishIngredient, Ingredient


class HolidayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user('host')
        cls.other = get_user_model().objects.create_user('other')
        cls.event = cls.owner.events.create(name='Ужин', date=date.today())
        cls.guest = cls.event.guests.create(name='Аня')
        cls.dish = Dish.objects.create(name='Пюре', category='side', instructions='Размять')
        cls.guest.favorite_dishes.add(cls.dish)

    def setUp(self):
        self.client.force_login(self.owner)

    def test_guest_confirmation_and_deletion(self):
        url = reverse('menu:guest-delete', args=[self.event.pk, self.guest.pk])
        self.assertContains(self.client.get(url), 'Аня')
        self.assertEqual(self.event.party_size, 1)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(self.event.party_size, 0)
        self.assertFalse(self.dish.fans.exists())

    def test_owner_only(self):
        self.client.force_login(self.other)
        url = reverse('menu:guest-delete', args=[self.event.pk, self.guest.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertEqual(self.event.party_size, 1)
        chart = reverse('menu:favorite-chart', args=[self.event.pk])
        self.assertEqual(self.client.get(chart).status_code, 404)

    def test_only_dish_votes(self):
        other = self.other.events.create(name='Обед', date=date.today())
        other.guests.create(name='Миша').favorite_dishes.add(self.dish)
        self.event.guests.create(name='Петя').favorite_dishes.add(self.dish)
        page = self.client.get(reverse('menu:event-statistics', args=[self.event.pk]))
        self.assertEqual(page.context['voters'], 2)
        self.assertEqual(page.context['favorites'][0]['votes'], 2)
        response = self.client.get(reverse('menu:favorite-chart', args=[self.event.pk]))
        self.assertIn('no-store', response['Cache-Control'])
        Image.open(BytesIO(response.content)).verify()

    def test_partial_shopping(self):
        salad = Dish.objects.create(name='Салат', category='salad')
        item = Ingredient.objects.create(name='Огурцы', unit='g')
        DishIngredient.objects.create(dish=salad, ingredient=item, quantity=200)
        self.event.menu_dishes.add(self.dish, salad)
        page = self.client.get(reverse('menu:event-shopping', args=[self.event.pk]))
        self.assertContains(page, 'Расчёт неполный')
        self.assertContains(page, 'Пюре')
        self.assertContains(page, '200 г')

    def test_scrape_and_preview(self):
        html = '<h1>Рецепт:Сок</h1><div class="mw-parser-output"><h2>Состав</h2><ul><li>100 г яблок</li></ul><h2>Приготовление</h2><p>Отжать.</p></div>'
        url = reverse('menu:online-recipe')
        with patch('services.online_recipes.build_opener') as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value = html.encode()
            page = self.client.post(url, {'title': 'Сок'})
            self.assertContains(page, '100 г яблок')
            self.assertContains(page, 'Отжать.')
            self.assertNotContains(page, 'Добавить в каталог')
        self.assertEqual(self.client.post(url, {'save': 1}).status_code, 403)
        self.assertTrue(recipe_url('https://example.com').startswith('https://ru.wikibooks.org/wiki/'))

    def test_borsch_first_complete_variant(self):
        html = """<h1>Рецепт:Украинский борщ</h1><div class="mw-parser-output">
            <h1>Первый</h1><dl><dt>Приготовление</dt></dl><p>Без состава.</p>
            <h1>Второй</h1><dl><dt>Ингредиенты<sup>[2]</sup></dt></dl>
            <ul><li>Свёкла</li></ul><dl><dt>Приготовление</dt></dl>
            <ol><li>Нарезать.</li><li>Сварить.</li></ol>
            <h1>Третий</h1><p>Другой рецепт.</p></div>"""
        result = parse_page(html.encode(), recipe_url('Борщ'))
        self.assertEqual(result.name, 'Второй')
        self.assertEqual(result.ingredients, ['Свёкла'])
        self.assertEqual(result.instructions.split(), ['Нарезать.', 'Сварить.'])

    @patch('services.online_recipes.download')
    def test_search_skips_unrelated_and_incomplete_pages(self, download):
        download.side_effect = [
            b'<html></html>',
            '{"query":{"search":[{"title":"Рецепт:Суп картофельный"},'
            '{"title":"Рецепт:Грибной суп"},{"title":"Рецепт:Грибной суп с рисом"}]}}'.encode(),
            b'<html></html>',
            ('<h1>Грибной суп с рисом</h1><div class="mw-parser-output">'
             '<p>Ингредиенты:</p><ul><li>Грибы</li></ul><p>Приготовление: Сварить.</p></div>').encode(),
        ]
        result, = find_recipes('суп грибной')
        self.assertEqual(result.source_title, 'Грибной суп с рисом')
        self.assertEqual(result.url, recipe_url(result.source_title))
        self.assertEqual(download.call_args.args[0], result.url)
        self.assertEqual(result.instructions, 'Сварить.')

    @patch('services.online_recipes.download')
    def test_search_limit(self, download):
        import json
        hits = [{'title': f'Рецепт:Суп {i}'} for i in range(10)]
        download.side_effect = [b'<html/>', json.dumps({'query': {'search': hits}})] + [b'<html/>'] * 4
        with self.assertRaisesMessage(RecipeImportError, 'Не нашли рецепт'):
            find_recipes('Суп')
        self.assertEqual(download.call_count, 6)

    @patch('services.online_recipes.download')
    def test_choose_second_recipe(self, download):
        from bs4 import BeautifulSoup
        admin = get_user_model().objects.create_superuser('admin', password=None)
        self.client.force_login(admin)
        html = ('<h1>Рецепт:Сок {0}</h1><div class="mw-parser-output">'
                '<h2>Состав</h2><ul><li>100 г {0}</li></ul>'
                '<h2>Приготовление</h2><p>Отжать {0}.</p></div>')
        download.side_effect = [
            html.format('яблоки').encode(),
            '{"query":{"search":[{"title":"Рецепт:Сок груши"}]}}'.encode(),
            html.format('груши').encode(),
        ]
        url = reverse('menu:online-recipe')
        page = self.client.post(url, {'title': 'Сок'})
        forms = BeautifulSoup(page.content, 'html.parser').select('details form')
        self.assertEqual(len(forms), 2)
        data = {field['name']: field.get('value', field.text)
                for field in forms[1].select('input,textarea')}
        data.update(save=1, servings=1, category='drink')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        dish = Dish.objects.get(name='Сок груши')
        self.assertEqual(dish.source_url, recipe_url('Сок груши'))
        self.assertEqual(dish.instructions, 'Отжать груши.')
        self.assertFalse(Dish.objects.filter(name='Сок яблоки').exists())

    def test_book_paragraphs_are_separate(self):
        html = """<h1>Суп</h1><div class="mw-parser-output">
            <p><b>С грибами.</b> Подготовить грибы и варить в бульоне.</p>
            <p>Норма продуктов на порцию: грибы 100 г, соль 0,5 г.</p>
            <p><b>С крупой.</b> Крупу промыть и добавить в кастрюлю.</p>
            <p>Для приготовления соуса смешать муку со сметаной и влить в кипящий отвар (75 г); добавить 5 г масла.</p>
            <p>На 200 г крупы (рис, пшено) — 500 мл воды, 10 г масла.</p></div>"""
        first, second = parse_variants(html.encode(), recipe_url('Суп'))
        self.assertEqual(first.ingredients, ['грибы 100 г', 'соль 0,5 г'])
        self.assertIn('соуса', second.instructions)
        self.assertNotIn('грибы', second.instructions)
        self.assertEqual(second.ingredients, ['200 г крупы (рис, пшено)', '500 мл воды', '10 г масла'])
        self.assertNotEqual(recipe_url('Суп', first.variant), recipe_url('Суп', second.variant))

    def test_portions_note_before_list(self):
        html = """<h1>Пирог</h1><div class="mw-parser-output"><h2>Состав</h2>
            <p>(на 10 человек)</p><ul><li>Мука</li></ul>
            <h2>Приготовление</h2><p>Замесить тесто.</p></div>"""
        self.assertEqual(parse_page(html.encode(), '').ingredients, ['Мука'])

    def test_manual_text_without_navigation(self):
        html = """<h1>Суп</h1><div class="mw-parser-output">
            <p>Варить овощи в кастрюле до мягкости, затем добавить специи.</p>
            <h2>См. также</h2><p>Салаты</p></div>"""
        draft, = parse_variants(html.encode(), '')
        self.assertFalse(draft.ingredients)
        self.assertNotIn('Салаты', draft.instructions)

    def test_unavailable_source(self):
        with self.assertRaises(RecipeImportError):
            parse_page(b'<html></html>', 'https://ru.wikibooks.org/')
        with patch('services.online_recipes.build_opener') as opener:
            opener.return_value.open.side_effect = TimeoutError()
            page = self.client.post(reverse('menu:online-recipe'), {'title': 'Сок'})
            self.assertContains(page, 'Не удалось связаться')

    def test_review_and_duplicate(self):
        admin = get_user_model().objects.create_superuser('admin', password=None)
        self.client.force_login(admin)
        url = reverse('menu:online-recipe')
        data = dict(save=1, name='Сок', source_title='Сок', servings=2,
                    category='drink', ingredients='по вкусу', instructions='Отжать.')
        self.assertContains(self.client.post(url, data), 'Не удалось разобрать')
        self.assertFalse(Dish.objects.filter(name='Сок').exists())
        data['ingredients'] = '200 г Яблоки'
        for _ in range(2):
            self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(Dish.objects.get(name='Сок').ingredients.count(), 1)
