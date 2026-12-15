from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, URLValidator
from django.db import models


class Event(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='events',
        verbose_name='организатор',
    )
    name = models.CharField('название', max_length=150)
    date = models.DateField('дата')
    guest_count = models.PositiveIntegerField(
        'количество гостей', blank=True, null=True, validators=[MinValueValidator(1)],
        help_text='Можно оставить пустым, чтобы считать гостей по именам.',
    )

    @property
    def party_size(self):
        return max(self.guest_count or 0, self.guests.count())

    menu_dishes = models.ManyToManyField(
        'Dish', related_name='event_menus', blank=True, verbose_name='блюда меню'
    )

    class Meta:
        ordering = ['date', 'name', 'pk']
        verbose_name = 'мероприятие'
        verbose_name_plural = 'мероприятия'

    def __str__(self):
        return self.name


class Guest(models.Model):
    favorite_dishes = models.ManyToManyField(
        'Dish', related_name='fans', blank=True, verbose_name='любимые блюда'
    )
    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name='guests', verbose_name='мероприятие'
    )
    name = models.CharField('имя', max_length=150)

    class Meta:
        ordering = ['name', 'pk']
        verbose_name = 'гость'
        verbose_name_plural = 'гости'

    def __str__(self):
        return self.name


class Ingredient(models.Model):
    class Unit(models.TextChoices):
        GRAM = 'g', 'г'
        MILLILITER = 'ml', 'мл'
        PIECE = 'pcs', 'шт.'

    name = models.CharField('название', max_length=150, unique=True)
    unit = models.CharField('единица измерения', max_length=3, choices=Unit)

    class Meta:
        ordering = ['name']
        verbose_name = 'ингредиент'
        verbose_name_plural = 'ингредиенты'

    def __str__(self):
        return self.name


class Dish(models.Model):
    class Category(models.TextChoices):
        APPETIZER = 'appetizer', 'Закуска'
        SALAD = 'salad', 'Салат'
        MAIN = 'main', 'Основное блюдо'
        SIDE = 'side', 'Гарнир'
        DESSERT = 'dessert', 'Десерт'
        DRINK = 'drink', 'Напиток'

    name = models.CharField('название', max_length=150)
    category = models.CharField('категория', max_length=10, choices=Category)
    description = models.TextField('описание', blank=True)
    photo_key = models.SlugField('ключ фотографии', max_length=50, blank=True)
    instructions = models.TextField('приготовление')
    source_url = models.URLField(
        'источник рецепта', max_length=500, blank=True, null=True, unique=True,
        validators=[URLValidator(schemes=['http', 'https'])],
    )
    servings = models.PositiveSmallIntegerField(
        'количество порций', default=1, validators=[MinValueValidator(1)]
    )
    ingredients = models.ManyToManyField(
        Ingredient, through='DishIngredient', related_name='dishes', verbose_name='ингредиенты'
    )

    class Meta:
        ordering = ['name', 'pk']
        verbose_name = 'блюдо'
        verbose_name_plural = 'блюда'
        constraints = [
            models.CheckConstraint(condition=models.Q(servings__gt=0), name='dish_servings_positive')
        ]

    def __str__(self):
        return self.name


class DishIngredient(models.Model):
    dish = models.ForeignKey(
        Dish, on_delete=models.CASCADE, related_name='ingredient_amounts', verbose_name='блюдо'
    )
    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.PROTECT, verbose_name='ингредиент'
    )
    quantity = models.DecimalField(
        'количество', max_digits=10, decimal_places=3,
        validators=[MinValueValidator(Decimal('0.001'))],
        help_text='Укажите количество в единице измерения ингредиента.',
    )

    class Meta:
        ordering = ['ingredient__name']
        verbose_name = 'ингредиент блюда'
        verbose_name_plural = 'ингредиенты блюда'
        constraints = [
            models.UniqueConstraint(fields=['dish', 'ingredient'], name='dish_ingredient_unique'),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name='ingredient_quantity_positive'),
        ]

    def __str__(self):
        return str(self.ingredient)


class GuestPreference(models.Model):
    class Kind(models.TextChoices):
        LIKES = 'likes', 'Любит'
        DISLIKES = 'dislikes', 'Не любит'
        EXCLUDES = 'excludes', 'Исключить'

    guest = models.ForeignKey(
        Guest, on_delete=models.CASCADE, related_name='preferences', verbose_name='гость'
    )
    ingredient = models.ForeignKey(
        Ingredient, on_delete=models.PROTECT, verbose_name='ингредиент'
    )
    kind = models.CharField('предпочтение', max_length=8, choices=Kind)

    class Meta:
        ordering = ['ingredient__name']
        verbose_name = 'предпочтение гостя'
        verbose_name_plural = 'предпочтения гостей'
        constraints = [
            models.UniqueConstraint(fields=['guest', 'ingredient'], name='guest_ingredient_unique')
        ]

    def __str__(self):
        return f'{self.ingredient} — {self.get_kind_display()}'
