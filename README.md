# IT-Com — учёт заявок на ремонт бытовой техники

Учебный проект для варианта В1_КОД 09.02.07-2-2024-ПУ по специальности 09.02.07. Клиент регистрирует заявку, оператор назначает мастера, мастер ведёт ремонт, а менеджер помогает с просроченными заявками и согласованием сроков.

Браузер → Flask → MySQL Connector/Python → MySQL 8.0. Docker Compose запускает один сервис `mysql`. Flask обслуживает HTML и CSS локально. SQL-схема, импорт, отчёты и резервное копирование доступны через MySQL Workbench.

## 1. Поднять MySQL

Установите Python 3.11 или 3.12, Docker с Compose v2 и MySQL Workbench 8.0 с поддержкой EER. Запустите Docker Desktop и откройте терминал в корне проекта.

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

В Bash скопируйте шаблон командой `cp .env.example .env`. В `.env` укажите собственные пароли для MySQL и подставьте результат команды в `SECRET_KEY`. Оставьте `DB_HOST=127.0.0.1`, `MYSQL_DATABASE=repair_db` и `MYSQL_USER=repair_app` для использования готовых SQL-скриптов. `DB_TIMEZONE` определяет часовой пояс дат интерфейса и базы. По умолчанию это Europe/Moscow.

```sh
docker compose config --quiet
docker compose pull
docker compose up -d --wait
docker compose ps
```

Compose публикует порт на `127.0.0.1:3307`. Если порт занят, поменяйте `DB_PORT` и используйте то же значение в Workbench. Параметры `MYSQL_*` и аккаунты Docker-образа применяются при создании пустого тома.

## 2. Создать схему в MySQL Workbench

Создайте подключение **Standard TCP/IP** к `127.0.0.1` на порту `3307` под пользователем `root` с паролем `MYSQL_ROOT_PASSWORD`. Нажмите **Test Connection**. Корневой аккаунт нужен для администрирования через опубликованный локальный порт, приложение использует `repair_app`.

Открывайте файлы через **File → Open SQL Script** и выполняйте каждый скрипт целиком в таком порядке.

1. [schema.sql](sql/schema.sql) создаёт базовую схему и справочники. Для модели базового варианта выполните Reverse Engineer на этом этапе.
2. [module3.sql](sql/module3.sql) добавляет роль менеджера, сроки и дополнительные назначения. Выполняется один раз.
3. [permissions.sql](sql/permissions.sql) ограничивает права `repair_app` чтением и конкретными операциями записи. Подключение `repair_app` можно отдельно сохранить в Workbench для проверки прав и запуска [отчётов](sql/reports.sql).

После обновления панели **Schemas** будут видны 12 таблиц. Для просмотра модели откройте [repair-db-eer.mwb](docs/repair-db-eer.mwb) через **File → Open Model** в MySQL Workbench 8.0, затем дважды нажмите **Repair DB - EER** в разделе **Model Overview**. Для просмотра самой модели подключение к серверу не требуется. В комплекте есть [вид модели из Workbench](docs/repair-db-workbench.png), [базовая](docs/erd-base.svg) и [итоговая](docs/erd-final.svg) ER-диаграммы, а также их исходники DOT. Для создания рабочей базы используйте SQL-скрипты выше: они сохраняют все проверки `CHECK` из задания. После изменения схемы новую модель можно снять через **Database → Reverse Engineer**. [Руководство Workbench](https://dev.mysql.com/doc/workbench/en/wb-reverse-engineer-live.html).

## 3. Создать пользователей и запустить сайт

PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe db.py
.\.venv\Scripts\python.exe seed_users.py --demo
.\.venv\Scripts\python.exe -m flask --app app run --host 127.0.0.1
```

Bash:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python db.py
.venv/bin/python seed_users.py --demo
.venv/bin/python -m flask --app app run --host 127.0.0.1
```

Откройте [страницу входа](http://127.0.0.1:5000/login). Команда `seed_users.py --demo` интерактивно запрашивает пароль длиной от 8 символов для пяти демонстрационных аккаунтов.

| Логин | Что проверить |
|---|---|
| `demo_client` | Создать заявку, уточнить описание, получить уведомление |
| `demo_operator` | Зарегистрировать клиента, назначить мастера, установить первоначальный срок |
| `demo_master` | Принять заявку, добавить комментарий и запчасть, завершить ремонт с отчётом |
| `demo_assistant` | Открыть заявку после назначения менеджером, добавить комментарий или запчасть |
| `demo_manager` | Найти просроченную заявку, назначить помощника, продлить срок после согласования |

Для демонстрации с готовыми заявками после создания аккаунтов один раз выполните [demo.sql](sql/demo.sql) в Workbench под `root`. В чистой базе появятся три учебные заявки, в том числе две готовые со средним временем выполнения 3 часа. Скрипт `seed_users.py` без флага создаёт одну учётную запись с отдельным паролем.

## 4. Проверить работу

Запустите `python -m pytest -v` из активированного виртуального окружения или вызовите интерпретатор из `.venv` напрямую. Настройка отдельной схемы `repair_test` для полного интеграционного сценария приведена в руководстве. Выход из Flask — **Ctrl+C**. Команда `docker compose stop` останавливает MySQL. При `docker compose down` именованный том сохраняется. Ключ `-v` удаляет том вместе с базой.

## Документация

- [Итоговая ER-диаграмма в draw.io](docs/erd-final.drawio) и [скриншот из редактора diagrams.net](docs/erd-drawio-screenshot.png).
- [Блок-схемы ГОСТ 19.701-90](docs/algorithms.pdf) и [исходник diagrams.net](docs/algorithms.drawio).
- [Руководство системного программиста](docs/system-programmer-guide.pdf) по структуре ГОСТ 19.503-79.
- [Спецификация и права ролей](docs/specification.md).
- [Протокол и скриншоты](docs/test-protocol.md).
- [Модификации и оценка качества кода](docs/quality-and-changes.md).

Шаблон подключения называется `.env.example`. Он содержит локальный адрес и условные значения. Файл `.env`, дампы из `backups/` и исходные импортные данные исключены из Git через `.gitignore`.

