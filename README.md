# АИС ППВ 1.0

Веб-приложение для организации пассажирских перевозок по вызову и сравнительных экспериментов на дорожной сети Балея. Два контура используют общее ядро DARP. Оперативные поездки выполняют пассажиры, диспетчер и водители. Исследовательский процесс работает в SUMO на копии параметров.

## Обновление рабочего стенда

Выполните из папки проекта в **VS Code → CMD** после получения обновлённого кода. Сначала завершите поездки и исследования, сохраните [резервную копию](docs/Data.md). Схема базы не менялась.

```cmd
docker compose build api && docker compose up -d --no-build --force-recreate init api worker
docker compose ps -a
start "" http://127.0.0.1:8000
```

Дождитесь статуса healthy у API. Если осталась старая страница, нажмите Ctrl+F5. Для проверки выберите «Диспетчер» → «Новая заявка» → «Автостанция» → «Рынок». Сравните карточки, переключите слой карты и отправьте заявку. Демонстрационные коэффициенты включаются в настройках администратора.

[Проверки и ограничения версии](docs/Task3.md) · [Модель дорожной сети](docs/RoadRouting.md) · [Сценарий показа](docs/Demo.md)

## Запуск на Windows 10 и 11 x64

Ориентир из ТЗ — 4 ядра, 8 ГБ оперативной памяти и 20 ГБ свободного места. В комплект входят собранный веб-клиент, карта и маршруты. Если вы скачали ZIP, распакуйте его в отдельную папку.

Команды выполняйте в **VS Code → Терминал → Создать терминал**. В меню рядом с кнопкой **+** выберите **Command Prompt (CMD)**.

### Подготовка

Установите [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) с WSL 2 и [VS Code](https://code.visualstudio.com/). Для клонирования понадобится [Git](https://git-scm.com/download/win). Запустите Docker Desktop в режиме Linux containers и дождитесь запуска движка.

```cmd
wsl -l -v
docker info --format "{{.OSType}}"
docker compose version
```

Docker должен вывести `linux` и версию Compose. Если он недоступен, проверьте в Docker Desktop настройку **Settings → General → Use the WSL 2 based engine**.

Если исходники уже на компьютере, откройте в VS Code папку с `compose.yaml` и `start.bat`. Чтобы получить новую копию из репозитория с исходниками, выполните в родительской папке

```cmd
git clone https://github.com/ZeneZ0/AIS_PPV.git
cd AIS_PPV
code .
```

### Первый запуск

В терминале проекта проверьте наличие файлов и запустите установку.

```cmd
dir compose.yaml start.bat .env.example networks\baley\manifest.json
start.bat
```

Сценарий вызывает встроенный Windows PowerShell, создаёт отсутствующий `.env` со случайными паролями, собирает образ, запускает сервисы и открывает браузер после ответа API. Для первой сборки нужен интернет. Храните `.env` локально и не публикуйте его в Git.

```cmd
docker compose ps -a
```

| Сервис | Ожидаемый результат |
| --- | --- |
| db | Up (healthy) — PostgreSQL с PostGIS готов |
| init | Exited (0) — миграции и загрузка данных завершены |
| api | Up (healthy) — сервер отвечает |
| worker | Up — фоновый обработчик запущен |

Откройте [АИС ППВ](http://127.0.0.1:8000), выберите «Диспетчер» и нажмите «Войти». В демонстрационном режиме все четыре роли доступны без пароля. Оставляйте стенд доступным только на своём компьютере и используйте учебные данные.

Для проверки выполните `test.bat`. Для других ролей откройте приложение в отдельных вкладках. Время отображается в часовом поясе устройства.

**Режим без учебных записей.** До первой инициализации чистой базы создайте `.env` по образцу `.env.example`, задайте уникальные пароли и установите `PPV_DEMO=0`. Администратор входит с логином `admin` и паролем из `ADMIN_PASSWORD`, затем создаёт водителей и диспетчеров. Смена режима сохраняет существующие записи.

### Повторный запуск и остановка

После запуска Docker Desktop выполните из папки проекта

```cmd
docker compose up -d
docker compose ps -a
```

Когда API получит статус healthy, откройте приложение.

```cmd
start "" http://127.0.0.1:8000
```

Перед остановкой дождитесь завершения серии экспериментов или отмените её. Для остановки с сохранением данных используйте `docker compose stop` или `stop.bat`. После изменения кода или встроенной дорожной сети выполните `docker compose up -d --build`.

**Не запускайте `docker compose down -v` для обычного перезапуска.** Эта команда удаляет том базы данных.

### Если запуск прервался

```cmd
docker compose ps -a
docker compose logs --tail 60 init db api worker
```

В текущем `compose.yaml` обе описанные ниже проблемы уже исправлены. Для старых копий проекта проверьте настройки по шагам ниже.

#### Connection refused на порту 5432

Проверьте готовность PostgreSQL по TCP.

```cmd
docker compose exec db pg_isready -h 127.0.0.1 -U ppv -d ppv
```

Если при первом запуске init стартовал слишком рано, в `compose.yaml` в разделе `services → db → healthcheck` задайте проверку

```yaml
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U ppv -d ppv"]
```

#### Не найден networks/baley/manifest.json

Сравните файлы в Windows, образе и контейнере Compose.

```cmd
dir networks\baley\manifest.json
docker run --rm ais-ppv:1 ls /srv/ppv/networks/baley/manifest.json
docker compose run --rm --no-deps init ls /srv/ppv/networks/baley/manifest.json
```

Если файл отсутствует только в Compose, подключённая папка скрывает данные образа. В `compose.yaml` в разделе `x-runtime → volumes` удалите только строку `- ./networks:/srv/ppv/networks`. Сохраните подключение `./data` и том базы. При таком запуске изменения дорожной сети требуют пересборки образа.

#### Применение исправлений Compose

Сохраните файл сочетанием Ctrl+S. Для уже собранного образа выполните

```cmd
docker compose config -q && docker compose up -d --no-build
docker compose ps -a
```

## Остальные варианты и диагностика

- Linux x86-64 с Compose V2 и OpenSSL — `sh setup.sh`. Версия стенда рассчитана на amd64. Приложение работает на порту 8000, его можно заменить в .env.
- Контейнеры и ошибки — `docker compose ps -a`, `docker compose logs --tail 80 init api worker db`. Успешный init завершается с кодом 0. Для проверки связи откройте `/api/public`. После обновления запускайте тот же стартовый скрипт. Клиент собирается командой `cd frontend && npm ci && npm run build` с Node.js 22.12+.
- Альтернативный запуск Python 3.12 на Linux — создайте venv, установите `python -m pip install -r requirements.txt`. Задайте DATABASE_URL в виде postgresql://user:password@host:port/db, PPV_DEMO=1 и DEMO_PASSWORD не короче 10 символов. Нужна отдельная PostgreSQL 16 с PostGIS 3.5 и правами миграции. Выполните `alembic upgrade head`, `python -m app.seed`, затем в двух окнах с этими же переменными `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` и `python -m app.worker`. Требуются системные библиотеки из Dockerfile. Для каждой команды рабочая папка содержит README.md.
- [Описание REST](docs/API.md) и [Swagger](http://127.0.0.1:8000/docs). Для установки PWA в Chrome или Edge откройте меню браузера на localhost и выберите установку приложения. Вне localhost нужны HTTPS и закрытая конфигурация доступа. Потеря связи не создаёт локальных подтверждений.

## Что показывать

[Демонстрация за 7–10 минут](docs/Demo.md) · [Математическое ядро и экономика](docs/Model.md) · [Данные, резервирование и перенос](docs/Data.md) · [Проверки и соответствие ТЗ](docs/Protocol.md) · [Исходный аудит](docs/01-audit.md)

![Выбор роли](docs/example/1280-entry.png)

Данные о дорогах и остановках — © [участники OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL 1.0. Подтверждение остановок выполнено только по открытой карте и автобусным отношениям OSM. Дата выгрузки и адрес запроса в networks/baley/config.json. Иллюстрация на входе художественная. Спрос, ставки, состав парка и расписания условные. Приложение предназначено для учебных испытаний. Использование в реальных перевозках требует проверки сети, безопасности и регламентов.

## Структура

|Путь|Назначение|
|---|---|
|app/main.py, auth.py|API, права, сеансы, проверка очереди|
|app/store.py, seed.py, migrations|PostgreSQL/PostGIS, первоначальные записи и схема|
|app/operations.py|Транзакции, рейсы, версии, подтверждения|
|app/geo.py, networks|Подготовка снимка OSM, матриц и сети SUMO|
|app/routing.py, economy.py, metrics.py|Поиск, оценка и показатели|
|app/research.py, worker.py, sumo.py|План опыта, очередь PostgreSQL, TraCI и выгрузка|
|frontend/src, static|React, TypeScript, Leaflet и готовая сборка|
|tests, scripts|Проверки, обслуживание и перенос|
|docs/checks, docs/example|Результаты измерений, снимки, CSV и журналы|
