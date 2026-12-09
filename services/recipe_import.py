import json
import re
from dataclasses import dataclass
from decimal import Decimal
from html import unescape
from urllib.parse import urldefrag, urlsplit

from bs4 import BeautifulSoup
from django.core.exceptions import ValidationError
from django.db import transaction

from menu.models import Dish, DishIngredient, Ingredient


class RecipeImportError(ValueError):
    pass


@dataclass(frozen=True)
class RecipeIngredient:
    name: str
    unit: Ingredient.Unit
    quantity: Decimal


@dataclass(frozen=True)
class ImportedRecipe:
    name: str
    description: str
    instructions: str
    servings: int
    source_url: str
    ingredients: list[RecipeIngredient]


UNITS = {
    'г': (Ingredient.Unit.GRAM, 1),
    'гр': (Ingredient.Unit.GRAM, 1),
    'g': (Ingredient.Unit.GRAM, 1),
    'кг': (Ingredient.Unit.GRAM, 1000),
    'kg': (Ingredient.Unit.GRAM, 1000),
    'мл': (Ingredient.Unit.MILLILITER, 1),
    'ml': (Ingredient.Unit.MILLILITER, 1),
    'л': (Ingredient.Unit.MILLILITER, 1000),
    'l': (Ingredient.Unit.MILLILITER, 1000),
    'шт': (Ingredient.Unit.PIECE, 1),
    'pcs': (Ingredient.Unit.PIECE, 1),
    'pc': (Ingredient.Unit.PIECE, 1),
}
MEASUREMENT = rf'(?P<quantity>[0-9]+(?:[.,][0-9]+)?)\s*(?P<unit>{"|".join(UNITS)})\.?'
QUANTITY_FIRST = re.compile(rf'{MEASUREMENT}\s+(?:of\s+)?(?P<name>.+)', re.IGNORECASE)
NAME_FIRST = re.compile(rf'(?P<name>.+?)\s+[-–—]\s*{MEASUREMENT}', re.IGNORECASE)
SERVINGS = re.compile(r'(?:на\s+)?([0-9]{1,5})(?:\s+(?:порци(?:я|и|й)|servings?))?', re.IGNORECASE)


def clean_text(value):
    if not isinstance(value, str):
        return ''
    if '<' in value:
        value = BeautifulSoup(value, 'html.parser').get_text(' ', strip=True)
    else:
        value = unescape(value)
    return ' '.join(value.split())


def recipe_nodes(value):
    if isinstance(value, list):
        for item in value:
            yield from recipe_nodes(item)
    elif isinstance(value, dict):
        kind = value.get('@type')
        types = kind if isinstance(kind, list) else [kind]
        if any(isinstance(item, str) and item.rsplit('/', 1)[-1] == 'Recipe' for item in types):
            yield value
        yield from recipe_nodes(value.get('@graph'))
        yield from recipe_nodes(value.get('mainEntity'))


def instruction_lines(value):
    if isinstance(value, list):
        for item in value:
            yield from instruction_lines(item)
    elif isinstance(value, dict) and 'itemListElement' in value:
        yield from instruction_lines(value['itemListElement'])
    else:
        text = clean_text(value.get('text') if isinstance(value, dict) else value)
        if not text:
            raise RecipeImportError('У каждого шага приготовления должно быть текстовое описание.')
        yield text


def read_servings(value):
    values = value if isinstance(value, list) else [value]
    matches = [SERVINGS.fullmatch(str(item).strip()) for item in values]
    counts = {int(match[1]) for match in matches if match}
    if len(counts) != 1 or 0 in counts:
        raise RecipeImportError('Укажите точное количество порций через --servings.')
    return counts.pop()


def read_ingredient(value):
    text = clean_text(value)
    match = QUANTITY_FIRST.fullmatch(text) or NAME_FIRST.fullmatch(text)
    if match is None:
        raise RecipeImportError(f'Не удалось разобрать количество и единицу ингредиента: {value!r}.')

    unit, multiplier = UNITS[match['unit'].lower()]
    amount = Decimal(match['quantity'].replace(',', '.')) * multiplier
    return RecipeIngredient(match['name'].strip(), unit, amount)


def parse_recipe(html: bytes, source_url: str | None = None, servings: int | None = None) -> ImportedRecipe:
    soup = BeautifulSoup(html, 'html.parser', from_encoding='utf-8')
    recipes = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or '')
        except json.JSONDecodeError:
            continue
        recipes.extend(recipe_nodes(data))

    if len(recipes) != 1:
        raise RecipeImportError('HTML-страница должна содержать один рецепт в формате JSON-LD Recipe.')

    recipe = recipes[0]
    name = clean_text(recipe.get('name'))
    instructions = '\n\n'.join(instruction_lines(recipe.get('recipeInstructions')))
    ingredient_lines = recipe.get('recipeIngredient')
    if not name or not instructions or not isinstance(ingredient_lines, list) or not ingredient_lines:
        raise RecipeImportError('У рецепта должны быть название, состав и шаги приготовления.')

    canonical = soup.select_one('link[rel="canonical"][href]')
    raw_url = source_url or (canonical['href'] if canonical else None) or recipe.get('url')
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise RecipeImportError('Укажите URL исходной страницы через --source-url.')
    try:
        page_url = urldefrag(raw_url.strip()).url
        source = urlsplit(page_url)
    except ValueError as error:
        raise RecipeImportError('Укажите корректный URL исходной страницы.') from error
    if source.username is not None:
        raise RecipeImportError('URL источника не должен содержать данные для входа.')

    return ImportedRecipe(
        name=name,
        description=clean_text(recipe.get('description')),
        instructions=instructions,
        servings=servings if servings is not None else read_servings(recipe.get('recipeYield')),
        source_url=page_url,
        ingredients=[read_ingredient(value) for value in ingredient_lines],
    )


@transaction.atomic
def store_recipe(recipe: ImportedRecipe, category: str) -> tuple[Dish, bool]:
    fields = {
        'name': recipe.name,
        'category': category,
        'description': recipe.description,
        'instructions': recipe.instructions,
        'servings': recipe.servings,
    }
    draft = Dish(source_url=recipe.source_url, **fields)
    draft.full_clean(validate_unique=False, validate_constraints=False)
    dish, created = Dish.objects.get_or_create(source_url=recipe.source_url, defaults=fields)
    if not created:
        return dish, False

    quantities: dict[str, RecipeIngredient] = {}
    for item in recipe.ingredients:
        key = item.name.casefold()
        previous = quantities.get(key)
        if previous is not None:
            if previous.unit != item.unit:
                raise RecipeImportError(f'У ингредиента «{item.name}» указаны разные единицы.')
            item = RecipeIngredient(previous.name, item.unit, previous.quantity + item.quantity)
        quantities[key] = item

    existing = {}
    for ingredient in Ingredient.objects.all():
        key = ingredient.name.casefold()
        if key in quantities:
            if key in existing:
                raise RecipeImportError(f'В каталоге несколько ингредиентов с именем «{ingredient.name}».')
            existing[key] = ingredient

    amounts = []
    for key, item in quantities.items():
        ingredient = existing.get(key)
        if ingredient is None:
            ingredient = Ingredient(name=item.name, unit=item.unit)
            ingredient.full_clean(validate_unique=False)
            ingredient.save()
        elif ingredient.unit != item.unit:
            raise RecipeImportError(f'Единица для «{ingredient.name}» не совпадает с единицей каталога.')

        amount = DishIngredient(dish=dish, ingredient=ingredient, quantity=item.quantity.normalize())
        try:
            amount.full_clean(validate_unique=False, validate_constraints=False)
        except ValidationError as error:
            raise RecipeImportError(f'Количество для «{ingredient.name}» недопустимо: {error.messages[0]}') from error
        amounts.append(amount)

    DishIngredient.objects.bulk_create(amounts)
    return dish, True
