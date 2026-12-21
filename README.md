# HolidayMenu — Что приготовить на праздник

Учебный проект №20. Приложение поможет составить меню для мероприятия с учётом предпочтений гостей и рассчитать количество продуктов.

## Попробовать HolidayMenu

- [Открыть сайт](https://lubotinskyi.pythonanywhere.com/) в браузере.
- [Открыть @holidaymenupython_bot](https://t.me/holidaymenupython_bot) в Telegram и нажать **HolidayMenu** рядом с полем сообщения.

Каталог доступен без регистрации. Чтобы составить меню, войдите в аккаунт HolidayMenu, создайте мероприятие и укажите число гостей. На вкладке «Гости» отметьте любимые блюда каждого участника. Затем откройте «Меню» → «Составить меню автоматически» и подтвердите выбор. На вкладке «Список продуктов» появится расчёт на всех гостей.

## Вклад участников

| Участник | Что реализовал и проверил |
| --- | --- |
| [sarphantinerain](https://github.com/sarphantinerain) | Создал основу проекта на Django, настроил регистрацию, права доступа и Docker Compose. Реализовал каталог и импорт рецептов, учёт предпочтений по ингредиентам, ручной выбор блюд, расчёт покупок и статистику. Добавил первые 35 тестов. |
| [lubotinskyi](https://github.com/lubotinskyi) | Добавил ввод числа гостей, выбор любимых блюд и автоматическое составление меню по голосам. Подключил расчёт порций по общему числу гостей. Проверил запуск в Docker, развернул сайт на PythonAnywhere и подключил Telegram Mini App. Добавил 6 тестов. |

## Локальный запуск в Windows

Выполните команды в терминале PowerShell из папки проекта. Проект проверен на Python 3.14 и Django 5.2 LTS.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py seed_catalog
.\venv\Scripts\python.exe manage.py runserver
```

Откройте <http://127.0.0.1:8000/>. Django создаёт локальную базу SQLite при применении миграций.

## Локальный запуск в Docker Compose

Для образа на Linux amd64 нужен процессор с поддержкой x86-64-v2. Если NumPy при запуске сообщает об отсутствии X86_V2, проверьте профиль процессора виртуальной машины. В QEMU проверен профиль Nehalem.

С запущенным Docker Desktop или Docker Engine и установленным Compose выполните из папки проекта:

```powershell
docker compose up --build -d --wait
docker compose exec web python manage.py test
```

Приложение доступно на <http://127.0.0.1:8001/>. Порт можно изменить через `HOLIDAYMENU_PORT`. При старте Django применяет миграции и заполняет пустой каталог. Чтобы добавить новые стартовые рецепты в существующий каталог, выполните `docker compose exec web python manage.py seed_catalog`. Контейнер использует отдельную базу SQLite в томе `sqlite_data`, который сохраняется после команды `docker compose down`.

Для создания администратора в базе контейнера используйте `docker compose exec web python manage.py createsuperuser`.

## Telegram Mini App

Путь `/telegram/` открывает главную страницу в Telegram и разворачивает окно Mini App. Вход и регистрация работают через учётные записи Django. Данные профиля Telegram не используются для входа. Укажите полный HTTPS-адрес этого пути в настройках кнопки меню бота. Токен бота приложению не требуется.

Для запуска через WSGI задайте `DJANGO_DEBUG=0`, отдельный случайный `DJANGO_SECRET_KEY`, имя сайта в `DJANGO_ALLOWED_HOSTS` и постоянный путь к SQLite в `DJANGO_DB_PATH`. Используйте `DJANGO_TRUST_HTTPS_PROXY=1` только за доверенным прокси, который сам устанавливает X-Forwarded-Proto. Выполните миграции, `seed_catalog --if-empty` и `collectstatic --noinput`. Настройте раздачу `/static/` из каталога `staticfiles/`.

## Учётные записи

Обычная учётная запись создаётся через ссылку «Регистрация» на главной странице. После входа открывается личный кабинет.

Создайте локального администратора, чтобы войти в панель <http://127.0.0.1:8000/admin/>.

```powershell
.\venv\Scripts\python.exe manage.py createsuperuser
```

## Тестирование

Локальная проверка прошла успешно (55 тестов). Системная проверка Django не выявила проблем.

Тесты проверяют регистрацию и права доступа, каталог и импорт рецептов, голоса гостей, подбор меню с учётом исключений, расчёт покупок и статистику. Отдельный тест проверяет, что страница запуска Mini App подключает Telegram SDK и параметры ссылки не дают доступа к чужой учётной записи.

Команда для повторной проверки из папки проекта в Windows

```powershell
.\venv\Scripts\python.exe manage.py test
```

## Каталог

Каталог включает 24 стартовых рецепта с фотографиями, по четыре на категорию. Команда `seed_catalog` добавляет отсутствующие стартовые блюда и оставляет существующие записи. Чтобы добавить свой рецепт, создайте ингредиенты в админке, затем добавьте блюдо с категорией, количеством порций, способом приготовления и количеством каждого ингредиента.

Количество ингредиента задаётся на весь рецепт. Единица измерения хранится у ингредиента, чтобы количества в разных блюдах можно было складывать.

## Импорт рецептов

Сохраните HTML-страницу с одним рецептом в формате Schema.org `Recipe` (JSON-LD) и запустите импорт из папки проекта.

```powershell
.\venv\Scripts\python.exe manage.py import_recipe .\recipe.html --category salad
```

Для категории можно указать `appetizer`, `salad`, `main`, `side`, `dessert` или `drink`. Если на странице отсутствует точное число порций или ссылка на источник, укажите `--servings 4` или `--source-url https://example.com/recipe`.

Импорт принимает строки с числом и единицей измерения, например `200 г сахар`, `масло — 0,25 л` и `2 шт. яйца`. Килограммы переводятся в граммы, литры в миллилитры. Строки с неподдерживаемой единицей, диапазоном или количеством «по вкусу» требуют ручного ввода через админку. При ошибке команда не сохраняет рецепт. Повторный запуск для того же URL оставляет существующую запись в каталоге.

## Мероприятия и гости

В мероприятии четыре вкладки — «Меню», «Гости», «Список продуктов» и «Статистика». Во вкладке «Меню» нажмите «Выбрать блюда». Категории открываются по одной, а выбор сохраняется при переходе между ними. Меню можно составить до добавления гостей.

При создании мероприятия или во вкладке «Гости» укажите общее количество гостей. Для расчёта порций не нужно вводить все имена. Если оставить поле пустым, число порций равно количеству добавленных гостей. Если имён станет больше указанного числа, порций будет достаточно для всех.

Добавьте гостей, чьи вкусы хотите учесть. В карточке каждого гостя отметьте любимые блюда и нажмите «Сохранить любимые блюда». Чтобы убрать все голоса гостя, снимите все отметки и сохраните выбор.

Во вкладке «Меню» нажмите «Составить меню автоматически». Сервис предложит по одному блюду из каждой доступной категории. Рецепты без состава или с исключёнными ингредиентами пропускаются. Сначала сравнивается число голосов гостей этого мероприятия, затем разность числа любящих и не любящих ингредиенты, затем предпочтение получает блюдо с меньшим числом отрицательных оценок. При равенстве используется порядок каталога. Подтвердите результат, чтобы заменить сохранённое меню и пересчитать покупки.

Предпочтения по ингредиентам сохраняются отдельно. В списке гостей нажмите «Предпочтения» и выберите для ингредиента «Любит», «Не любит» или «Исключить». Предпочтения можно пропустить, изменить или убрать.

Варианты в каждой категории сортируются с учётом предпочтений гостей. Блюда с ингредиентами, которые кто-то просит исключить, остаются видимыми с предупреждением. Сохранённое меню меняется только по вашему выбору.

Список продуктов рассчитывается по сохранённым блюдам. Для каждого блюда берётся по одной порции на гостя. Количество ингредиента из рецепта умножается на число гостей и делится на исходное число порций. Затем количества одинаковых ингредиентов складываются. Итог округляется вверх до целых штук или до тысячных долей грамма и миллилитра.

Откройте «Статистика предпочтений» на странице мероприятия. Pandas подсчитывает, сколько гостей любят, не любят или просят исключить каждый ингредиент. Matplotlib строит диаграмму для десяти самых часто отмечаемых ингредиентов. Таблица содержит все указанные предпочтения по мероприятию.

В статистике также есть рейтинг любимых блюд. Django считает голоса отдельных гостей этого мероприятия, Seaborn строит диаграмму для первых десяти блюд. Таблица показывает все блюда с голосами.

Во вкладке «Гости» можно удалить гостя с подтверждением. Его голоса исчезнут, а заданное вручную число участников сохранится. Для пересчёта уже сохранённого меню запустите автоподбор повторно.

Если у части блюд нет состава, список продуктов покажет предупреждение и названия пропущенных блюд.

## Рецепты из интернета

Войдите в аккаунт и откройте «Каталог» → «Рецепты из интернета». Введите название, например «борщ» или «суп грибной». Приложение проверяет точное название и ищет через MediaWiki API другие рецепты со всеми словами запроса в заголовке. Проверяются до пяти страниц. В выдаче до 12 вариантов, включая несколько рецептов с одной страницы. Нажмите на название, чтобы посмотреть состав и приготовление. Сотрудник с правами добавления может раскрыть «Выбрать для каталога» у нужного варианта. Сервер загружает HTML из русского Викиучебника по HTTPS. BeautifulSoup извлекает ингредиенты и приготовление. Поддерживаются списки и абзацы с нормой продуктов после инструкции. Если разделить текст не удалось, доступен черновик для ручного разбора. Количества и единицы перед сохранением нужно проверить.

Для сохранения в общий каталог нужны статус сотрудника и права на добавление блюд, ингредиентов и связей между ними. Проверьте порции, категорию и приведите каждую строку состава к виду «500 г Творог». Это нужно для расчёта покупок.

## Интерфейс

Проект использует локальную копию Bootstrap 5.3.9. Стили, лицензия и фотография главной страницы хранятся в `static/`.

Фотографии каталога созданы встроенным ImageGen. Каждое блюдо загружает отдельный файл WebP из `static/menu/dishes/`.

<details>
<summary>Промпты для фотографий каталога</summary>

> Use case: photorealistic-natural. Generate a single raster photo atlas for a Russian holiday recipe catalog: an exact 3-column by 2-row edge-to-edge contact sheet of SIX separate square editorial food photographs. Row 1 left to right: (1) toasted bruschetta topped with chopped red tomatoes and basil; (2) fluted tartlet shells filled with soft cheese and topped with cucumber slices and dill; (3) Russian Olivier salad with tiny diced boiled potato, carrot, chicken, pickle, egg and peas in a creamy dressing in a white bowl. Row 2 left to right: (4) Greek salad with tomato, cucumber, black olives and crumbled feta; (5) juicy roasted chicken thighs with rosemary on a ceramic plate; (6) baked salmon fillets with lemon slices and dill. Each dish must be fully centered within its own tile with breathing space. Seams are at exactly one-third and two-thirds of the width and halfway down the height; no borders, gutters, overlapping objects, letters or labels. Landscape 3:2, daylight, warm cream stone backgrounds, natural textures, distinct dishes, appetizing and realistic.

> Use case: photorealistic-natural. Generate a single raster photo atlas for a Russian holiday recipe catalog: an exact 3-column by 2-row edge-to-edge contact sheet of SIX separate square editorial food photographs. Row 1 left to right: (1) golden rustic potato wedges with herbs in a ceramic dish; (2) colorful roasted vegetables, red bell pepper, zucchini, and carrots; (3) rich square chocolate brownies stacked on a small ceramic plate. Row 2 left to right: (4) an individual golden apple crumble in a ceramic ramekin beside a few apple slices; (5) dark red cranberry mors drink in a clear glass with cranberries beside it; (6) yellow citrus lemonade in a clear glass with lemon and orange slices. Each dish or drink must be centered within its own tile with breathing space. Seams are at exactly one-third and two-thirds of the width and halfway down the height; no borders, gutters, overlapping objects, letters or labels. Landscape 3:2, daylight, warm cream stone backgrounds, natural textures, distinct dishes, appetizing and realistic.

> Photorealistic editorial food photography atlas for HolidayMenu. Output one landscape 3:2 image with a precise two-row, three-column edge-to-edge grid of six separate square photos. Top row left to right: sliced lavash pinwheels with chicken, fresh cucumber and soft cheese; caprese skewers of cherry tomatoes, small mozzarella balls and basil; roasted beet salad with crumbled feta and arugula. Bottom row left to right: cabbage, carrot and apple coleslaw in a creamy dressing; sliced oven-roasted turkey breast with orange wedges; slices of roast pork with soft baked apple wedges. Warm neutral ceramic plates and stone settings, bright window light, fully centered dishes, realistic textures. Tile boundaries at exactly thirds across and halfway down, no gaps or borders, no text, no labels, no garnish crossing tiles.

> Photorealistic editorial food photography atlas for HolidayMenu. Output one landscape 3:2 image with a precise two-row, three-column edge-to-edge grid of six separate square photos. Top row left to right: cooked rice with peas, diced carrots and red bell pepper; orange roasted sweet potato wedges with sprigs of thyme; a glass cup of layered fresh curd and berry dessert with blueberries and raspberries. Bottom row left to right: cinnamon-baked pear halves on a ceramic plate; clear glass jug and glass of pale amber apple and pear compote with slices of those fruits; clear glass cup of golden ginger tea with a slice of lemon and fresh ginger beside it. Warm neutral ceramics, bright window light, centered subjects and realistic textures. Tile boundaries exactly at thirds across and halfway down, no gaps, borders, labels or text, no objects crossing tiles.

</details>

## Структура

- `config/` — настройки и маршруты Django.
- `menu/` — основное приложение.
- `templates/` и `static/` — шаблоны и статические файлы.
- `services/` — код подбора блюд, импорта рецептов и анализа данных.
- `menu/tests.py` — автоматические тесты.
