from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from services.menu_selection import group_menu_options, score_dishes
from services.shopping_list import build_shopping_list

from .models import Dish, DishIngredient, Event, Guest, GuestPreference, Ingredient


class AccountTests(TestCase):
    password = 'Example-passphrase-348!'

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='host', password=self.password
        )

    def test_telegram_launch_is_public_but_does_not_log_in_from_url_parameters(self):
        response = self.client.get(reverse('menu:telegram'), {'user': self.user.pk})
        self.assertContains(response, 'telegram-web-app.js')
        self.assertContains(response, 'menu/telegram.js')
        self.assertTrue(response.wsgi_request.user.is_anonymous)
        self.assertIn('https://web.telegram.org', response['Content-Security-Policy'])
        self.assertNotContains(self.client.get('/'), 'telegram-web-app.js')
        self.assertEqual(self.client.get('/admin/login/')['X-Frame-Options'], 'DENY')

    def test_registration_creates_an_ordinary_user(self):
        response = self.client.post(
            reverse('menu:register'),
            {
                'username': 'new-host',
                'password1': self.password,
                'password2': self.password,
                'is_staff': 'true',
                'is_superuser': 'true',
            },
        )

        self.assertRedirects(response, reverse('menu:login'))
        user = get_user_model().objects.get(username='new-host')
        self.assertTrue(user.check_password(self.password))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_registration_with_mismatched_passwords_displays_errors(self):
        response = self.client.post(
            reverse('menu:register'),
            {
                'username': 'new-host',
                'password1': self.password,
                'password2': 'a-different-password!',
            },
        )

        self.assertIn('password2', response.context['form'].errors)
        self.assertFalse(get_user_model().objects.filter(username='new-host').exists())

    def test_dashboard_redirects_guest_and_opens_after_login(self):
        dashboard_url = reverse('menu:dashboard')
        login_url = reverse('menu:login')
        response = self.client.get(dashboard_url)
        self.assertRedirects(response, f'{login_url}?next={dashboard_url}')

        response = self.client.post(
            login_url,
            {'username': self.user.username, 'password': self.password, 'next': dashboard_url},
            follow=True,
        )
        self.assertRedirects(response, dashboard_url)
        self.assertContains(response, self.user.username)

    def test_incorrect_password_does_not_log_in(self):
        response = self.client.post(
            reverse('menu:login'),
            {'username': self.user.username, 'password': 'wrong-password'},
        )

        self.assertTrue(response.context['form'].non_field_errors())
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_redirect_stays_on_site(self):
        response = self.client.post(
            reverse('menu:login'),
            {
                'username': self.user.username,
                'password': self.password,
                'next': 'https://example.com/',
            },
        )

        self.assertRedirects(response, reverse('menu:dashboard'))

    def test_logout_requires_post_and_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        logout_url = reverse('menu:logout')

        self.assertEqual(client.get(logout_url).status_code, 405)
        self.assertEqual(client.post(logout_url).status_code, 403)
        self.assertIn('_auth_user_id', client.session)

        client.get(reverse('menu:dashboard'))
        response = client.post(
            logout_url, {'csrfmiddlewaretoken': client.cookies['csrftoken'].value}
        )
        self.assertRedirects(response, reverse('menu:home'))
        self.assertNotIn('_auth_user_id', client.session)

    def test_admin_requires_staff_account(self):
        admin_url = reverse('admin:index')
        self.client.force_login(self.user)
        self.assertRedirects(
            self.client.get(admin_url), f"{reverse('admin:login')}?next={admin_url}"
        )

        administrator = get_user_model().objects.create_superuser(
            username='administrator', password=self.password
        )
        self.client.force_login(administrator)
        self.assertEqual(self.client.get(admin_url).status_code, 200)


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.apple = Ingredient.objects.create(name='Яблоко', unit=Ingredient.Unit.GRAM)
        cls.dish = Dish.objects.create(
            name='Яблочный салат', category=Dish.Category.SALAD,
            servings=4, instructions='Нарежьте яблоки и перемешайте.',
        )
        DishIngredient.objects.create(dish=cls.dish, ingredient=cls.apple, quantity=250)

    def test_guest_can_filter_catalog_and_open_recipe(self):
        Dish.objects.create(
            name='Чай', category=Dish.Category.DRINK, instructions='Заварите чай.',
        )
        response = self.client.get(reverse('menu:catalog'), {'category': Dish.Category.SALAD})
        self.assertContains(response, self.dish.name)
        self.assertNotContains(response, 'Чай')

        response = self.client.get(reverse('menu:dish-detail', args=[self.dish.pk]))
        self.assertContains(response, 'Яблоко')
        self.assertContains(response, '250 г')
        self.assertContains(response, self.dish.instructions)

    def test_catalog_paginates_matching_dishes(self):
        Dish.objects.bulk_create([
            Dish(name=f'Напиток {index:02}', category=Dish.Category.DRINK, instructions='Смешайте.')
            for index in range(13)
        ])
        url = reverse('menu:catalog')
        response = self.client.get(url, {'category': Dish.Category.DRINK})
        self.assertContains(response, 'href="?category=drink&amp;page=2"')
        self.assertNotContains(response, 'Напиток 12')

        response = self.client.get(url, {'category': Dish.Category.DRINK, 'page': 2})
        self.assertContains(response, 'Напиток 12')
        self.assertNotContains(response, self.dish.name)

    def test_unknown_dish_returns_404(self):
        response = self.client.get(reverse('menu:dish-detail', args=[self.dish.pk + 1]))
        self.assertEqual(response.status_code, 404)

    def test_dish_requires_positive_quantity_and_unique_ingredient(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            DishIngredient.objects.create(dish=self.dish, ingredient=self.apple, quantity=100)

        sugar = Ingredient.objects.create(name='Сахар', unit=Ingredient.Unit.GRAM)
        with self.assertRaises(IntegrityError), transaction.atomic():
            DishIngredient.objects.create(dish=self.dish, ingredient=sugar, quantity=Decimal('0'))

    def test_admin_can_add_dish_with_an_ingredient(self):
        self.client.force_login(get_user_model().objects.create_superuser(username='cook'))
        response = self.client.post(reverse('admin:menu_dish_add'), {
            'name': 'Печёное яблоко',
            'category': Dish.Category.DESSERT,
            'servings': '2',
            'instructions': 'Запеките яблоки.',
            'ingredient_amounts-TOTAL_FORMS': '1',
            'ingredient_amounts-INITIAL_FORMS': '0',
            'ingredient_amounts-0-ingredient': self.apple.pk,
            'ingredient_amounts-0-quantity': '300',
            '_save': 'Сохранить',
        })
        self.assertRedirects(response, reverse('admin:menu_dish_changelist'))
        dish = Dish.objects.get(name='Печёное яблоко')
        self.assertEqual(dish.ingredient_amounts.get(ingredient=self.apple).quantity, 300)


class EventModelTests(TestCase):
    def test_preference_belongs_to_guest_and_ingredient(self):
        host = get_user_model().objects.create_user(username='event-host')
        event = Event.objects.create(owner=host, name='Ужин', date=date(2026, 12, 31))
        guest = event.guests.create(name='Анна')
        ingredient = Ingredient.objects.create(name='Молоко', unit=Ingredient.Unit.MILLILITER)
        preference = guest.preferences.create(ingredient=ingredient, kind=GuestPreference.Kind.EXCLUDES)

        self.assertEqual(host.events.get(), event)
        self.assertEqual(event.guests.get().preferences.get(), preference)
        with self.assertRaises(IntegrityError), transaction.atomic():
            guest.preferences.create(ingredient=ingredient, kind=GuestPreference.Kind.LIKES)


class EventViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.host = users.create_user(username='party-host')
        cls.other_host = users.create_user(username='other-host')
        cls.other_event = Event.objects.create(
            owner=cls.other_host, name='Чужой ужин', date=date(2026, 12, 31)
        )
        cls.other_guest = cls.other_event.guests.create(name='Чужой гость')
        cls.apple = Ingredient.objects.create(name='Яблоко', unit=Ingredient.Unit.GRAM)

    def test_guest_must_sign_in_to_create_an_event(self):
        url = reverse('menu:event-create')
        response = self.client.post(url, {'name': 'Праздник', 'date': '2026-12-31'})
        self.assertRedirects(response, f"{reverse('menu:login')}?next={url}")
        self.assertFalse(Event.objects.filter(name='Праздник').exists())

    def test_owner_can_create_event_add_guest_and_update_preference(self):
        self.client.force_login(self.host)
        response = self.client.post(reverse('menu:event-create'), {
            'name': 'Праздник',
            'date': '2026-12-30',
            'owner': self.other_host.pk,
        })
        event = self.host.events.get()
        self.assertEqual(event.date, date(2026, 12, 30))
        event_url = reverse('menu:event-detail', args=[event.pk])
        self.assertRedirects(response, event_url)

        response = self.client.get(reverse('menu:dashboard'))
        self.assertContains(response, 'Праздник')
        self.assertNotContains(response, self.other_event.name)

        guests_url = reverse('menu:event-guests', args=[event.pk])
        response = self.client.post(guests_url, {'name': 'Анна', 'event': self.other_event.pk})
        guest = event.guests.get(name='Анна')
        guest_url = reverse('menu:guest-detail', args=[event.pk, guest.pk])
        self.assertRedirects(response, guests_url)
        self.assertContains(self.client.get(guests_url), guest_url)
        self.assertContains(self.client.get(guest_url), 'Пропустить')
        self.assertNotContains(self.client.get(event_url), 'Добавить гостя')

        for kind in (GuestPreference.Kind.LIKES, GuestPreference.Kind.EXCLUDES):
            response = self.client.post(guest_url, {'ingredient': self.apple.pk, 'kind': kind})
            self.assertRedirects(response, guest_url)

        self.assertEqual(guest.preferences.get(ingredient=self.apple).kind, GuestPreference.Kind.EXCLUDES)
        self.assertContains(self.client.get(guest_url), 'Исключить')
        preference = guest.preferences.get()
        remove_url = reverse('menu:guest-preference-remove', args=[event.pk, guest.pk, preference.pk])
        self.assertEqual(self.client.get(remove_url).status_code, 405)
        self.assertRedirects(self.client.post(remove_url), guest_url)
        self.assertFalse(guest.preferences.exists())

    def test_other_users_cannot_read_or_change_event_or_guest(self):
        self.client.force_login(self.host)
        event_url = reverse('menu:event-detail', args=[self.other_event.pk])
        guest_url = reverse('menu:guest-detail', args=[self.other_event.pk, self.other_guest.pk])

        self.assertEqual(self.client.get(event_url).status_code, 404)
        guests_url = reverse('menu:event-guests', args=[self.other_event.pk])
        self.assertEqual(self.client.post(guests_url, {'name': 'Анна'}).status_code, 404)
        self.assertEqual(self.client.get(guest_url).status_code, 404)
        response = self.client.post(
            guest_url, {'ingredient': self.apple.pk, 'kind': GuestPreference.Kind.LIKES}
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.other_event.guests.count(), 1)
        self.assertFalse(self.other_guest.preferences.exists())

    def test_invalid_date_is_displayed_without_creating_event(self):
        self.client.force_login(self.host)
        response = self.client.post(
            reverse('menu:event-create'), {'name': 'Праздник', 'date': '2026-02-31'}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('date', response.context['form'].errors)
        self.assertFalse(self.host.events.exists())


class MenuSelectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.host = get_user_model().objects.create_user(username='menu-host')
        cls.event = cls.host.events.create(name='Праздник', date=date(2026, 12, 31))
        cls.anna = cls.event.guests.create(name='Анна')
        cls.boris = cls.event.guests.create(name='Борис')
        cls.apple = Ingredient.objects.create(name='Яблоко', unit=Ingredient.Unit.GRAM)
        cls.pear = Ingredient.objects.create(name='Груша', unit=Ingredient.Unit.GRAM)
        cls.nuts = Ingredient.objects.create(name='Орехи', unit=Ingredient.Unit.GRAM)

    def add_dish(self, name, ingredients, category=Dish.Category.DESSERT):
        dish = Dish.objects.create(name=name, category=category, instructions='Смешайте.')
        for ingredient in ingredients:
            DishIngredient.objects.create(dish=dish, ingredient=ingredient, quantity=100)
        return dish

    def test_planned_count_scales_shopping_without_named_guests(self):
        self.client.force_login(self.host)
        data = {'name': 'Ужин', 'date': '2026-12-30', 'guest_count': 10}
        self.client.post(reverse('menu:event-create'), data)
        event = self.host.events.get(name='Ужин')
        event.menu_dishes.add(self.add_dish('Пюре', [self.apple]))
        shopping = reverse('menu:event-shopping', args=[event.pk])
        self.assertEqual(self.client.get(shopping).context['shopping_list'][0].quantity, 1000)
        url = reverse('menu:event-guests', args=[event.pk])
        self.client.post(url, {'name': 'Саша'})
        self.client.post(url, {'action': 'count', 'guest_count': 5})
        self.assertEqual(self.client.get(shopping).context['guest_count'], 5)
        for invalid in [0, -1, '1.5']:
            response = self.client.post(url, {'action': 'count', 'guest_count': invalid})
            self.assertIn('guest_count', response.context['count_form'].errors)
        self.client.post(url, {'action': 'count', 'guest_count': ''})
        self.assertEqual(self.client.get(shopping).context['guest_count'], 1)

    def test_favorites_can_be_selected_and_cleared(self):
        self.client.force_login(self.host)
        a = self.add_dish('Пирог', [self.apple])
        b = self.add_dish('Сок', [self.pear], Dish.Category.DRINK)
        url = reverse('menu:guest-detail', args=[self.event.pk, self.anna.pk])
        response = self.client.post(url, {'action': 'favorites', 'favorite_dishes': [a.pk, b.pk]})
        self.assertRedirects(response, url)
        self.assertContains(self.client.get(url), 'checked', count=2)
        self.assertEqual(self.anna.favorite_dishes.count(), 2)
        self.client.post(url, {'action': 'favorites'})
        self.assertFalse(self.anna.favorite_dishes.exists())

    def test_automatic_selection_uses_event_votes_and_preserves_menu_until_saved(self):
        self.client.force_login(self.host)
        loser = self.add_dish('А', [self.pear])
        winner = self.add_dish('Б', [self.apple])
        drink = self.add_dish('Сок', [self.pear], Dish.Category.DRINK)
        self.anna.favorite_dishes.add(winner, loser)
        self.boris.favorite_dishes.add(winner)
        other = self.host.events.create(name='Ужин', date=self.event.date)
        other.guests.create(name='Ира').favorite_dishes.add(loser)
        self.event.menu_dishes.add(loser)
        url = reverse('menu:auto-menu', args=[self.event.pk])
        self.assertContains(self.client.get(url), 'Голосов за блюдо — 2')
        self.assertEqual(self.event.menu_dishes.get(), loser)
        self.assertRedirects(self.client.post(url), reverse('menu:event-menu', args=[self.event.pk]))
        self.assertCountEqual(self.event.menu_dishes.all(), [winner, drink])

    def test_automatic_selection_skips_conflicts_and_empty_recipes(self):
        self.client.force_login(self.host)
        conflict = self.add_dish('Пирог', [self.nuts])
        safe = self.add_dish('Яблоки', [self.apple])
        incomplete = self.add_dish('Без состава', [])
        self.anna.favorite_dishes.add(conflict, incomplete)
        self.boris.preferences.create(ingredient=self.nuts, kind=GuestPreference.Kind.EXCLUDES)
        url = reverse('menu:auto-menu', args=[self.event.pk])
        self.client.post(url)
        self.assertEqual(self.event.menu_dishes.get(), safe)
        self.boris.preferences.create(ingredient=self.apple, kind=GuestPreference.Kind.EXCLUDES)
        self.assertContains(self.client.post(url), 'Нет доступных блюд')
        self.assertEqual(self.event.menu_dishes.get(), safe)

    def test_other_user_cannot_generate_menu_or_change_favorites(self):
        self.client.force_login(get_user_model().objects.create_user(username='other-host'))
        url = reverse('menu:guest-detail', args=[self.event.pk, self.anna.pk])
        self.assertEqual(self.client.post(url, {'action': 'favorites'}).status_code, 404)
        auto = reverse('menu:auto-menu', args=[self.event.pk])
        self.assertEqual(self.client.post(auto).status_code, 404)

    def test_groups_alternatives_and_flags_exclusions(self):
        incomplete = self.add_dish('Без состава', [])
        conflict = self.add_dish('Ореховый десерт', [self.nuts, self.apple])
        self.add_dish('Слабый вариант', [self.pear])
        fruit = self.add_dish('Фруктовый десерт', [self.apple, self.pear])
        drink = self.add_dish('Яблочный сок', [self.apple], Dish.Category.DRINK)
        for ingredient in (self.apple, self.pear, self.nuts):
            self.anna.preferences.create(ingredient=ingredient, kind=GuestPreference.Kind.LIKES)
        self.boris.preferences.create(ingredient=self.apple, kind=GuestPreference.Kind.LIKES)
        self.boris.preferences.create(ingredient=self.pear, kind=GuestPreference.Kind.DISLIKES)
        self.boris.preferences.create(ingredient=self.nuts, kind=GuestPreference.Kind.EXCLUDES)
        unrelated_event = self.host.events.create(name='Другой праздник', date=date(2026, 12, 30))
        unrelated_event.guests.create(name='Вера').preferences.create(
            ingredient=self.apple, kind=GuestPreference.Kind.EXCLUDES
        )

        options = score_dishes(self.event, Dish.objects.all())
        categories = group_menu_options(options)

        self.assertEqual([group[0].dish for _, group in categories], [fruit, drink])
        best_dessert = categories[0][1][0]
        self.assertEqual((best_dessert.likes, best_dessert.dislikes), (2, 1))
        by_dish = {option.dish: option for option in options}
        self.assertEqual(by_dish[conflict].excluded_ingredients, ('Орехи',))
        self.assertFalse(by_dish[conflict].recommendable)
        self.assertFalse(by_dish[incomplete].recommendable)

    def test_equal_scores_prefer_fewer_dislikes_then_catalog_order(self):
        self.anna.preferences.create(ingredient=self.pear, kind=GuestPreference.Kind.LIKES)
        self.boris.preferences.create(ingredient=self.pear, kind=GuestPreference.Kind.DISLIKES)
        self.add_dish('А. Груша', [self.pear])
        first_neutral = self.add_dish('Б. Яблоко', [self.apple])
        self.add_dish('В. Яблоко', [self.apple])

        (_, options), = group_menu_options(score_dishes(self.event, Dish.objects.all()))
        self.assertEqual(options[0].dish, first_neutral)

    def test_menu_page_shows_recommendations_only_to_owner(self):
        dish = self.add_dish('Фруктовый десерт', [self.apple])
        menu_url = reverse('menu:event-menu-choose', args=[self.event.pk, Dish.Category.DESSERT])
        self.assertRedirects(
            self.client.get(menu_url), f"{reverse('menu:login')}?next={menu_url}"
        )

        other_host = get_user_model().objects.create_user(username='different-host')
        self.client.force_login(other_host)
        self.assertEqual(self.client.get(menu_url).status_code, 404)
        self.assertEqual(self.client.post(menu_url, {'dishes': [dish.pk]}).status_code, 404)
        self.assertFalse(self.event.menu_dishes.exists())

        self.client.force_login(self.host)
        response = self.client.get(menu_url)
        self.assertContains(response, dish.name)
        self.assertContains(response, 'Предлагаем')

    def test_owner_can_save_alternatives_before_adding_guests(self):
        self.client.force_login(self.host)
        empty_event = self.host.events.create(name='Другой праздник', date=date(2026, 12, 30))
        menu_url = reverse('menu:event-menu-choose', args=[empty_event.pk, Dish.Category.DESSERT])
        drink_url = reverse('menu:event-menu-choose', args=[empty_event.pk, Dish.Category.DRINK])
        fruit = self.add_dish('Фрукты', [self.apple])
        pie = self.add_dish('Пирог', [self.pear])
        tea = self.add_dish('Чай', [self.apple], Dish.Category.DRINK)
        empty_event.menu_dishes.add(tea)

        response = self.client.get(menu_url)
        self.assertContains(response, 'Выберите блюда')
        self.assertContains(response, fruit.name)
        self.assertNotContains(response, tea.name)
        response = self.client.post(menu_url, {'dishes': [fruit.pk, pie.pk], 'destination': 'drink'})
        self.assertRedirects(response, drink_url)
        self.assertCountEqual(empty_event.menu_dishes.all(), [fruit, pie, tea])

        response = self.client.post(menu_url, {'dishes': [tea.pk]})
        self.assertContains(response, 'alert-danger')
        self.assertCountEqual(empty_event.menu_dishes.all(), [fruit, pie, tea])
        response = self.client.post(drink_url, {})
        self.assertRedirects(response, reverse('menu:event-menu', args=[empty_event.pk]))
        self.assertCountEqual(empty_event.menu_dishes.all(), [fruit, pie])
        self.assertContains(self.client.get(reverse('menu:event-shopping', args=[empty_event.pk])), 'Добавьте гостей')

    def test_later_preferences_flag_saved_dishes_without_replacing_them(self):
        self.client.force_login(self.host)
        fruit = self.add_dish('Фрукты', [self.apple])
        self.add_dish('Пирог', [self.pear])
        self.event.menu_dishes.add(fruit)
        self.anna.preferences.create(ingredient=self.apple, kind=GuestPreference.Kind.EXCLUDES)

        response = self.client.get(reverse('menu:event-menu', args=[self.event.pk]))
        self.assertContains(response, 'Гости просят исключить Яблоко')
        self.assertNotContains(response, 'name="dishes"')
        self.assertEqual(self.event.menu_dishes.get(), fruit)


class ShoppingListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.apple = Ingredient.objects.create(name='Яблоко', unit=Ingredient.Unit.GRAM)
        cls.egg = Ingredient.objects.create(name='Яйцо', unit=Ingredient.Unit.PIECE)
        cls.oil = Ingredient.objects.create(name='Масло', unit=Ingredient.Unit.MILLILITER)

    def test_scales_and_combines_selected_recipes_on_the_menu_page(self):
        host = get_user_model().objects.create_user(username='shopping-host')
        event = host.events.create(name='Праздник', date=date(2026, 12, 31))
        event.guests.create(name='Анна')
        event.guests.create(name='Борис')
        salad = Dish.objects.create(
            name='Салат', category=Dish.Category.SALAD, servings=4, instructions='Смешайте.'
        )
        dessert = Dish.objects.create(
            name='Десерт', category=Dish.Category.DESSERT, servings=3, instructions='Запеките.'
        )
        DishIngredient.objects.create(dish=salad, ingredient=self.apple, quantity=100)
        DishIngredient.objects.create(dish=dessert, ingredient=self.apple, quantity=75)
        DishIngredient.objects.create(dish=salad, ingredient=self.egg, quantity=1)
        DishIngredient.objects.create(dish=salad, ingredient=self.oil, quantity=Decimal('45.5'))
        extra = Dish.objects.create(
            name='Другой салат', category=Dish.Category.SALAD, instructions='Смешайте.'
        )
        DishIngredient.objects.create(dish=extra, ingredient=self.apple, quantity=300)
        event.menu_dishes.add(salad, dessert)

        self.client.force_login(host)
        response = self.client.get(reverse('menu:event-shopping', args=[event.pk]))
        self.assertContains(response, 'Список продуктов')
        self.assertContains(response, '100 г')
        self.assertContains(response, '1 шт.')
        self.assertEqual(
            {item.ingredient: item.quantity for item in response.context['shopping_list']},
            {self.apple: Decimal('100'), self.egg: Decimal('1'), self.oil: Decimal('22.75')},
        )

        event.guests.create(name='Вера')
        response = self.client.get(reverse('menu:event-shopping', args=[event.pk]))
        self.assertContains(response, '150 г')

    def test_rounds_totals_only_after_combining_recipes(self):
        dishes = []
        for category in (Dish.Category.APPETIZER, Dish.Category.SALAD, Dish.Category.MAIN):
            dish = Dish.objects.create(
                name=category.label, category=category, servings=3, instructions='Смешайте.'
            )
            DishIngredient.objects.create(dish=dish, ingredient=self.egg, quantity=1)
            dishes.append(dish)
        DishIngredient.objects.create(dish=dishes[0], ingredient=self.oil, quantity=1)

        items = build_shopping_list(dishes, servings=1)

        self.assertEqual(
            {item.ingredient: item.quantity for item in items},
            {self.egg: Decimal('1'), self.oil: Decimal('0.334')},
        )
