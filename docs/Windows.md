# Запуск АИС ППВ на Windows

Команды выполняйте в **VS Code → Терминал → Создать терминал**. В меню рядом с кнопкой **+** выберите **Command Prompt (CMD)**.

## Подготовка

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

## Первый запуск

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

## Повторный запуск и остановка

После запуска Docker Desktop выполните из папки проекта

```cmd
docker compose up -d
docker compose ps -a
```

Когда API получит статус healthy, откройте приложение.

```cmd
start "" http://127.0.0.1:8000
```

Для остановки с сохранением данных используйте `docker compose stop`. После изменения кода или встроенной дорожной сети выполните `docker compose up -d --build`.

**Не запускайте `docker compose down -v` для обычного перезапуска.** Эта команда удаляет том базы данных.

## Если запуск прервался

```cmd
docker compose ps -a
docker compose logs --tail 60 init db api worker
```

В текущем `compose.yaml` обе описанные ниже проблемы уже исправлены. Для старых копий проекта проверьте настройки по шагам ниже.

### Connection refused на порту 5432

Проверьте готовность PostgreSQL по TCP.

```cmd
docker compose exec db pg_isready -h 127.0.0.1 -U ppv -d ppv
```

Если при первом запуске init стартовал слишком рано, в `compose.yaml` в разделе `services → db → healthcheck` задайте проверку

```yaml
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U ppv -d ppv"]
```

### Не найден networks/baley/manifest.json

Сравните файлы в Windows, образе и контейнере Compose.

```cmd
dir networks\baley\manifest.json
docker run --rm ais-ppv:1 ls /srv/ppv/networks/baley/manifest.json
docker compose run --rm --no-deps init ls /srv/ppv/networks/baley/manifest.json
```

Если файл отсутствует только в Compose, подключённая папка скрывает данные образа. В `compose.yaml` в разделе `x-runtime → volumes` удалите только строку `- ./networks:/srv/ppv/networks`. Сохраните подключение `./data` и том базы. При таком запуске изменения дорожной сети требуют пересборки образа.

### Применение исправлений Compose

Сохраните файл сочетанием Ctrl+S. Для уже собранного образа выполните

```cmd
docker compose config -q && docker compose up -d --no-build
docker compose ps -a
```
