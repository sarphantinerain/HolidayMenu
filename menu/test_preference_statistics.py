from datetime import date
from io import BytesIO

from PIL import Image
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from services.preference_statistics import IngredientPreferenceCounts

from .models import GuestPreference, Ingredient


class EventStatisticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user(username='report-host')
        cls.other_owner = users.create_user(username='other-report-host')
        cls.event = cls.owner.events.create(name='Праздник', date=date(2026, 12, 31))
        anna = cls.event.guests.create(name='Анна')
        boris = cls.event.guests.create(name='Борис')
        vera = cls.event.guests.create(name='Вера')
        cls.event.guests.create(name='Глеб')
        apple = Ingredient.objects.create(name='Яблоко', unit=Ingredient.Unit.GRAM)
        pear = Ingredient.objects.create(name='Груша', unit=Ingredient.Unit.GRAM)
        anna.preferences.create(ingredient=apple, kind=GuestPreference.Kind.LIKES)
        anna.preferences.create(ingredient=pear, kind=GuestPreference.Kind.LIKES)
        boris.preferences.create(ingredient=apple, kind=GuestPreference.Kind.DISLIKES)
        vera.preferences.create(ingredient=apple, kind=GuestPreference.Kind.EXCLUDES)
        other_event = cls.other_owner.events.create(name='Другой праздник', date=date(2026, 12, 31))
        other_event.guests.create(name='Олег').preferences.create(
            ingredient=apple, kind=GuestPreference.Kind.EXCLUDES
        )

    def test_statistics_counts_only_the_events_preferences(self):
        self.client.force_login(self.owner)
        self.assertContains(
            self.client.get(reverse('menu:event-detail', args=[self.event.pk])),
            reverse('menu:event-statistics', args=[self.event.pk]),
        )
        response = self.client.get(reverse('menu:event-statistics', args=[self.event.pk]))

        self.assertContains(response, '3 из 4')
        self.assertEqual(response.context['report'].ingredients, [
            IngredientPreferenceCounts('Яблоко', 1, 1, 1),
            IngredientPreferenceCounts('Груша', 1, 0, 0),
        ])

    def test_owner_can_open_the_png_chart(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('menu:event-statistics-chart', args=[self.event.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertIn('no-store', response['Cache-Control'])
        with Image.open(BytesIO(response.content)) as chart:
            self.assertEqual(chart.format, 'PNG')
            chart.verify()

    def test_statistics_and_chart_are_private(self):
        for route in ('menu:event-statistics', 'menu:event-statistics-chart'):
            url = reverse(route, args=[self.event.pk])
            self.assertRedirects(
                self.client.get(url), f"{reverse('menu:login')}?next={url}"
            )
            self.client.force_login(self.other_owner)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.client.logout()

    def test_empty_event_renders_without_a_chart(self):
        self.client.force_login(self.owner)
        event = self.owner.events.create(name='Без гостей', date=date(2026, 12, 30))
        chart_url = reverse('menu:event-statistics-chart', args=[event.pk])
        response = self.client.get(reverse('menu:event-statistics', args=[event.pk]))

        self.assertContains(response, 'Предпочтения появятся здесь')
        self.assertNotContains(response, chart_url)
        self.assertEqual(self.client.get(chart_url).status_code, 404)
