from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from bs4 import BeautifulSoup

from .recipe_import import RecipeImportError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass
class OnlineRecipe:
    name: str
    ingredients: list[str]
    instructions: str
    url: str


def recipe_url(title):
    # «Борщ» в Викиучебнике — оглавление без рецептов.
    if title.strip().casefold() in ('борщ', 'украинский борщ', 'борщ украинский'):
        title = 'Украинский борщ'
    slug = title.strip().replace(' ', '_')
    slug = slug[:1].upper() + slug[1:]
    return 'https://ru.wikibooks.org/wiki/' + quote('Рецепт:' + slug, safe=':')


def parse_page(html, url):
    soup = BeautifulSoup(html, 'html.parser', from_encoding='utf-8')
    content = soup.select_one('.mw-parser-output')
    heading = soup.find('h1')
    ingredients, steps = [], []
    section = None
    if content and heading:
        for extra in content.select('sup, .mw-editsection, table, .navbox'):
            extra.decompose()
        for tag in content.select('h1,h2,h3,h4,h5,h6,dt,p,ol,ul'):
            text = tag.get_text(' ', strip=True)
            if tag.name.startswith('h') or tag.name == 'dt':
                if steps:
                    break
                key = text.casefold().strip(': ')
                if tag.name == 'h1':
                    heading = tag
                    section = None
                    ingredients = []
                elif key in ('ингредиенты', 'состав', 'продукты'):
                    section = 'ingredients'
                elif key in ('приготовление', 'способ приготовления', 'процесс приготовления'):
                    section = 'steps' if ingredients else None
                else:
                    section = None
                    ingredients = []
            elif section == 'ingredients' and tag.name in ('ul', 'ol') and not ingredients:
                ingredients = [li.get_text(' ', strip=True) for li in tag.find_all('li', recursive=False)]
            elif section == 'steps' and text and not tag.find_parent(['ul', 'ol']):
                if tag.name in ('ol', 'ul'):
                    steps.extend(li.get_text(' ', strip=True) for li in tag.find_all('li', recursive=False))
                else:
                    steps.append(text)
    if not ingredients or not steps:
        raise RecipeImportError('На странице нет отдельного списка ингредиентов и шагов. Попробуйте «Сырники».')
    return OnlineRecipe(heading.get_text(strip=True).removeprefix('Рецепт:'),
                        ingredients, '\n\n'.join(steps), url)


def fetch_recipe(title):
    url = recipe_url(title)
    request = Request(url, headers={
        'User-Agent': 'HolidayMenu/1.0 (https://github.com/sarphantinerain/HolidayMenu)',
    })
    limit = 2_000_000
    try:
        with build_opener(NoRedirect()).open(request, timeout=7) as response:
            html = response.read(limit + 1)
    except HTTPError as exc:
        if exc.code == 404:
            raise RecipeImportError('Рецепт не найден. Проверьте точное название.') from exc
        raise RecipeImportError('Викиучебник не отдал страницу. Попробуйте позже.') from exc
    except (OSError, HTTPException) as exc:
        raise RecipeImportError('Не удалось связаться с Викиучебником. Повторите позже.') from exc
    if len(html) > limit:
        raise RecipeImportError('Страница слишком большая для импорта.')
    return parse_page(html, url)
