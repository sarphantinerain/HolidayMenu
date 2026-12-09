# HolidayMenu — Что приготовить на праздник

Учебный проект №20. Приложение поможет составить меню для мероприятия с учётом предпочтений гостей и рассчитать количество продуктов.

## Локальный запуск в Windows

Выполните команды в терминале PowerShell из папки проекта. Проект проверен на Python 3.14 и Django 5.2 LTS.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py runserver
```

Откройте <http://127.0.0.1:8000/>. Django создаёт локальную базу SQLite при применении миграций.

## Учётные записи

Обычная учётная запись создаётся через ссылку «Регистрация» на главной странице. После входа открывается личный кабинет.

Создайте локального администратора, чтобы войти в панель <http://127.0.0.1:8000/admin/>.

```powershell
.\venv\Scripts\python.exe manage.py createsuperuser
```

Для проверки регистрации, входа и доступа к страницам выполните `.\venv\Scripts\python.exe manage.py test`.

## Структура

- `config/` — настройки и маршруты Django.
- `menu/` — основное приложение.
- `templates/` и `static/` — шаблоны и статические файлы.
- `services/` — код подбора блюд, импорта рецептов и анализа данных.
- `menu/tests.py` — тесты регистрации и доступа.
