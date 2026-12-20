import json
import re
from time import monotonic
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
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
    source_title: str = ""


def recipe_url(title):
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
        for tag in content.select('h1,h2,h3,h4,h5,h6,dt,dd,p,ol,ul'):
            if tag.name == 'dd':
                if section == 'ingredients' and not tag.find('dd'):
                    ingredients.append(tag.get_text(' ', strip=True))
                continue
            text = tag.get_text(' ', strip=True)
            if tag.name == 'p':
                label, sep, body = text.partition(':')
                if sep and label.casefold().strip() in ('ингредиенты', 'состав', 'приготовление'):
                    if steps:
                        break
                    if label.casefold().strip() == 'приготовление':
                        if ingredients and body.strip():
                            steps.append(body.strip())
                            break
                        section = 'steps' if ingredients else None
                    else:
                        section = 'ingredients'
                    continue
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
        raise NoRecipe('На странице нет состава и приготовления.')
    return OnlineRecipe(heading.get_text(strip=True).removeprefix('Рецепт:'),
                        ingredients, '\n\n'.join(steps), url)


class NoRecipe(RecipeImportError):
    """Страница отсутствует или не содержит пригодного рецепта."""


def download(url, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise RecipeImportError('Поиск занял слишком много времени. Уточните название.')
    request = Request(url, headers={
        'User-Agent': 'HolidayMenu/1.0 (https://github.com/sarphantinerain/HolidayMenu)',
    })
    limit = 2_000_000
    try:
        with build_opener(NoRedirect()).open(request, timeout=min(7, remaining)) as response:
            html = response.read(limit + 1)
    except HTTPError as exc:
        if exc.code in (301, 302, 404):
            raise NoRecipe('Страница не найдена.') from exc
        raise RecipeImportError('Викиучебник не отдал страницу. Попробуйте позже.') from exc
    except (OSError, HTTPException) as exc:
        raise RecipeImportError('Не удалось связаться с Викиучебником. Повторите позже.') from exc
    if len(html) > limit:
        raise RecipeImportError('Страница слишком большая для импорта.')
    return html


def words(title):
    return re.findall(r'[^\W_]+', title.casefold().replace('ё', 'е'))


def candidates(title, deadline):
    yield title
    tokens = words(title)
    if not tokens:
        return
    params = urlencode({
        'action': 'query', 'format': 'json', 'list': 'search',
        'srnamespace': 104,  # Раздел «Рецепт» русского Викиучебника
        'srsearch': 'intitle:' + ' '.join(tokens), 'srprop': '', 'srlimit': 15,
    })
    data = download('https://ru.wikibooks.org/w/api.php?' + params, deadline)
    try:
        hits = json.loads(data)['query']['search']
    except (ValueError, KeyError, TypeError) as exc:
        raise RecipeImportError('Поиск Викиучебника недоступен. Повторите позже.') from exc

    seen = {title}
    for hit in hits:
        name = hit['title'].removeprefix('Рецепт:')
        if name in seen or len(name) > 150 or not set(tokens).issubset(words(name)):
            continue
        seen.add(name)
        yield name
        if len(seen) >= 5:
            break


def find_recipes(title):
    deadline = monotonic() + 15
    title = ' '.join(title.split())
    results = []
    error = None
    try:
        for name in candidates(title[:1].upper() + title[1:], deadline):
            url = recipe_url(name)
            try:
                recipe = parse_page(download(url, deadline), url)
            except NoRecipe:
                continue
            except RecipeImportError as exc:
                error = exc
                if monotonic() >= deadline:
                    break
                continue
            recipe.source_title = name
            results.append(recipe)
    except RecipeImportError as exc:
        # Сбой поиска не должен скрывать уже загруженный рецепт.
        error = exc
    if results:
        return results
    if error:
        raise error
    raise RecipeImportError('Не нашли рецепт с составом и приготовлением. Попробуйте другое название или меньше слов.')
