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
    variant: int = 1


def recipe_url(title, variant=None):
    slug = title.strip().replace(' ', '_')
    slug = slug[:1].upper() + slug[1:]
    suffix = f'#variant-{variant}' if variant and variant > 1 else ''
    return 'https://ru.wikibooks.org/wiki/' + quote('Рецепт:' + slug, safe=':') + suffix


def split_products(text):
    """Запятые внутри скобок и десятичных дробей относятся к продукту."""
    text = re.sub(r'^На\s+(?=\d)(.+?)\s+[—–-]\s+', r'\1, ', text, count=1, flags=re.I)
    parts = []
    depth = start = 0
    for i, char in enumerate(text):
        if char == '(':
            depth += 1
        elif char == ')':
            depth = max(0, depth - 1)
        elif not depth and char in ',;':
            if char == ',' and i and text[i-1].isdigit() and text[i+1:i+2].isdigit():
                continue
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [s.strip(' .') for s in parts if s.strip(' .')]


PRODUCTS = re.compile(r'ингредиенты|состав|продукты|норма продуктов(?: на [^:]+)?', re.I)
METHOD = re.compile(r'(?:способ |процесс |технология )?приготовлени[ея]|как приготовить', re.I)
AMOUNT = re.compile(r'\d\s*(?:г|гр|кг|мл|л|шт|стакан\w*|ст|ч)\b', re.I)


def structured(tags, title, url):
    name = title
    ingredients, steps = [], []
    section = None
    for tag in tags:
        text = tag.get_text(' ', strip=True)
        if not text:
            continue
        label, sep, body = text.partition(':')
        heading = tag.name.startswith('h') or tag.name == 'dt'
        if heading or (tag.name == 'p' and sep):
            key = label.strip()
            if PRODUCTS.fullmatch(key):
                if ingredients and steps:
                    yield OnlineRecipe(name, ingredients, '\n\n'.join(steps), url)
                section, ingredients, steps = 'ingredients', split_products(body), []
                continue
            if METHOD.fullmatch(key):
                section = 'steps' if ingredients else None
                if section and body.strip():
                    steps.append(body.strip())
                continue
            if heading:
                if ingredients and steps:
                    yield OnlineRecipe(name, ingredients, '\n\n'.join(steps), url)
                name = text.removeprefix('Рецепт:')
                if title.casefold() not in name.casefold() and tag.name != 'h1':
                    name = f'{title} — {name}'
                section, ingredients, steps = None, [], []
                continue
        if tag.name in ('ul', 'ol'):
            items = [li.get_text(' ', strip=True) for li in tag.find_all('li', recursive=False)]
            if section == 'ingredients' and not ingredients:
                ingredients = items
            elif section == 'steps':
                steps.extend(items)
        elif section == 'ingredients':
            if tag.name == 'dd' and not tag.find('dd'):
                ingredients.append(text)
            elif tag.name == 'p' and not ingredients and not text.endswith(':') and not text.startswith('('):
                ingredients = split_products(text)
        elif section == 'steps' and tag.name == 'p':
            steps.append(text)
    if ingredients and steps:
        yield OnlineRecipe(name, ingredients, '\n\n'.join(steps), url)


def prose(tags, title, url):
    """В старых книгах после описания блюда приводят норму продуктов."""
    name, steps = title, []
    for tag in tags:
        text = tag.get_text(' ', strip=True)
        if not text:
            continue
        if tag.name != 'p' or text.endswith(':'):
            if PRODUCTS.fullmatch(text.rstrip(':')) or METHOD.fullmatch(text.rstrip(':')):
                name = ''
                steps = []
                continue
            steps = []
            name = text if tag.name.startswith('h') else title
            continue
        label, sep, body = text.partition(':')
        if not name:
            continue
        explicit = sep and PRODUCTS.fullmatch(label.strip())
        items = split_products(body.strip() if explicit else text)
        measured = sum(bool(AMOUNT.search(item)) for item in items)
        if explicit or (measured >= 2 and measured * 2 >= len(items)
                        and len(items[0]) <= 65 and AMOUNT.search(items[0])
                        and not re.search(r'[.!?]\s+[А-ЯЁ]', text)):
            if steps and items and len(' '.join(steps)) > 25:
                yield OnlineRecipe(name, items, '\n\n'.join(steps), url)
            name, steps = title, []
            continue
        bold = tag.find(['b', 'strong'])
        if bold and text.startswith(bold.get_text(strip=True)):
            name = bold.get_text(strip=True).rstrip('.')
            steps = []
        steps.append(text)


def parse_variants(html, url):
    soup = BeautifulSoup(html, 'html.parser', from_encoding='utf-8')
    content = soup.select_one('.mw-parser-output')
    heading = soup.find('h1')
    if not content or not heading:
        raise NoRecipe('Страница не содержит рецепта.')
    title = heading.get_text(strip=True).removeprefix('Рецепт:')
    for extra in content.select('sup, .mw-editsection, table, .navbox, script, style'):
        extra.decompose()
    tags = []
    for tag in content.select('h1,h2,h3,h4,h5,h6,dt,dd,p,ol,ul'):
        if tag.name.startswith('h') and tag.get_text(strip=True).casefold() in (
                'см. также', 'примечания', 'ссылки', 'литература', 'источники'):
            break
        if not tag.find_parent(['ul', 'ol']):
            tags.append(tag)
    recipes = []
    seen = set()
    for parser in (structured, prose):
        for recipe in parser(tags, title, url):
            key = (recipe.name, tuple(recipe.ingredients))
            if key in seen or not any(recipe.ingredients):
                continue
            seen.add(key)
            recipe.variant = len(recipes) + 1
            recipes.append(recipe)
    if not recipes:
        raw = '\n\n'.join(t.get_text(' ', strip=True) for t in tags if t.name in ('p', 'ol', 'ul'))
        if len(raw.strip()) < 50:
            raise NoRecipe('Недостаточно текста для разбора.')
        recipes.append(OnlineRecipe(title, [], raw[:12000], url))
    return recipes


def parse_page(html, url):
    for recipe in parse_variants(html, url):
        if recipe.ingredients:
            return recipe
    raise NoRecipe('На странице нет состава и приготовления.')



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
    results, extra, manual = [], [], []
    error = None
    try:
        for name in candidates(title[:1].upper() + title[1:], deadline):
            url = recipe_url(name)
            try:
                variants = parse_variants(download(url, deadline), url)
            except NoRecipe:
                continue
            except RecipeImportError as exc:
                error = exc
                if monotonic() >= deadline:
                    break
                continue
            for recipe in variants:
                recipe.source_title = name
            if variants[0].ingredients:
                results.append(variants[0])
                extra.extend(variants[1:])
            else:
                manual.append(variants[0])
    except RecipeImportError as exc:
        # Сбой поиска не должен скрывать уже загруженный рецепт.
        error = exc
    if results or manual:
        return (results + extra + manual)[:12]
    if error:
        raise error
    raise RecipeImportError('Не нашли рецепт с составом и приготовлением. Попробуйте другое название или меньше слов.')
