from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from menu.models import Dish
from services.recipe_import import RecipeImportError, parse_recipe, store_recipe


class Command(BaseCommand):
    help = 'Импортирует рецепт из сохранённой HTML-страницы с разметкой JSON-LD Recipe.'

    def add_arguments(self, parser):
        parser.add_argument('html_file', type=Path, help='Путь к HTML-файлу.')
        parser.add_argument('--category', choices=Dish.Category.values, required=True)
        parser.add_argument('--servings', type=int, help='Количество порций для всего рецепта.')
        parser.add_argument('--source-url', help='URL исходной страницы, если его нет в HTML.')

    def handle(self, *args, **options):
        try:
            recipe = parse_recipe(
                options['html_file'].read_bytes(),
                source_url=options['source_url'],
                servings=options['servings'],
            )
            dish, created = store_recipe(recipe, options['category'])
        except (OSError, RecipeImportError) as error:
            raise CommandError(str(error)) from error
        except ValidationError as error:
            raise CommandError(' '.join(error.messages)) from error

        if created:
            self.stdout.write(self.style.SUCCESS(f'Импортировано: {dish.name} (#{dish.pk}).'))
        else:
            self.stdout.write(f'Рецепт уже в каталоге: {dish.name} (#{dish.pk}).')
