# UniFlow — Intelligent University Document Management Assistant

AI-портал, который помогает студентам и абитуриентам разбираться с университетскими документами:
загрузка, автоматическое определение типа, извлечение ключевых полей с проверкой пользователем
и краткое summary, поиск нужной университетской формы и AI-ассистент по процедурам.
Реализованы user stories **US1–US6**; схема БД заложена под US7–US14.

**Все данные — пользователи, документы, оригиналы файлов, результаты AI, каталог форм, база знаний и история чата — хранятся в PostgreSQL.**
JSON-файлов и папки `uploads/` в проекте больше нет.

## Стек
Flask 3 · PostgreSQL 16 · Flask-SQLAlchemy · Flask-Migrate (Alembic) · psycopg 3 · pdfplumber · python-docx ·
vanilla JS · pytest · Docker Compose · gunicorn. Опционально — Google Gemini API.

## Быстрый старт (Docker, рекомендовано)
```bash
cp .env.example .env          # необязательно для локальной разработки, но лучше сразу
docker compose up --build
```
Открыть http://localhost:5000. При старте контейнер сам выполняет `flask db upgrade` и `flask seed`.

**Код подтверждения email при локальном запуске.** Если `MAIL_SERVER` не задан, письмо не отправляется,
а печатается в лог контейнера. Код видно в терминале с `docker compose up` или командой
`docker compose logs -f web`. Чтобы письма приходили на настоящую почту, заполните `MAIL_*` в `.env`
(см. раздел «Почта»).
Код смонтирован в контейнер, Flask перезапускается при изменениях.

Тесты в Docker:
```bash
docker compose run --rm web pytest
```
База `uniflow_test` создаётся автоматически при первом запуске volume (`docker/init-test-db.sql`).
Если volume был создан раньше: `docker compose exec postgres createdb -U uniflow uniflow_test`.

## Запуск без Docker
Нужны Python 3.11+ и PostgreSQL 16.
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                    # заполнить SECRET_KEY
createdb -U postgres -O uniflow uniflow                 # или через pgAdmin
createdb -U postgres -O uniflow uniflow_test
flask db upgrade
flask seed
flask run
```
`SECRET_KEY` сгенерировать: `python -c "import secrets; print(secrets.token_hex(32))"`.
Только PostgreSQL можно поднять и в Docker: `docker compose up -d postgres`.

Тесты: `pytest` (берёт `TEST_DATABASE_URL`, по умолчанию `localhost:5432/uniflow_test`).
Фикстура создаёт таблицы один раз за сессию и делает `TRUNCATE` перед каждым тестом.
Тесты откажутся запускаться, если `TEST_DATABASE_URL` совпадает с `DATABASE_URL`.

## Конфигурация (`.env`)
| Переменная | Назначение |
|---|---|
| `APP_ENV` | `development` / `testing` / `production` (классы в `config.py`) |
| `SECRET_KEY` | обязателен; без него приложение не стартует. В production ключи `dev-…` и короче 32 символов отклоняются |
| `DATABASE_URL` | `postgresql+psycopg://user:pass@host:5432/db` (формат `postgres://` от Render/Neon конвертируется автоматически) |
| `TEST_DATABASE_URL` | отдельная БД для pytest |
| `SEED_STAFF_EMAIL/PASSWORD`, `SEED_ADMIN_EMAIL/PASSWORD` | аккаунты для `flask seed` (в production пароли обязательны) |
| `GEMINI_API_KEY` | бесплатный ключ Google Gemini (https://aistudio.google.com/apikey); пусто → rule-based AI; задан → Gemini с fallback на правила |
| `GEMINI_MODEL` | модель Gemini (по умолчанию `gemini-2.5-flash`) |
| `AI_CONFIDENCE_THRESHOLD` | порог уверенности классификации (по умолчанию 0.5) |

## Регистрация и подтверждение email
- **Студент** регистрируется только с почтой университета: `…@sdu.edu.kz` или поддомен (`…@stu.sdu.edu.kz`).
  Внешние адреса (gmail, mail.ru) и похожие домены (`notsdu.edu.kz`, `sdu.edu.kz.evil.com`) отклоняются.
  Домен задаётся `STUDENT_EMAIL_DOMAIN`.
- **Абитуриент** может использовать любую почту.
- После регистрации на почту приходит 6-значный код. Пока email не подтверждён, войти нельзя (`403`).
  Код действует 15 минут, даётся 5 попыток, повторная отправка не чаще раза в 60 секунд.
  В БД хранится только HMAC-SHA256 кода (таблица `email_verifications`).
- Если неподтверждённый аккаунт заброшен (код истёк), владелец почты может зарегистрироваться заново.
- После подтверждения пользователь попадает на ознакомительный тур `/welcome`, затем в рабочее пространство `/app`.

## Почта

**Пошаговая инструкция для Windows + Gmail:** [EMAIL_SETUP_RU.md](EMAIL_SETUP_RU.md).
Для проверки реальной отправки до регистрации: `docker compose exec web flask mail-check you@example.com`.
Можно скопировать `.env.gmail.example` в `.env`, заполнить адрес и пароль приложения и перезапустить Docker.

| Переменная | Назначение |
|---|---|
| `MAIL_SERVER`, `MAIL_PORT` | SMTP-сервер; пусто → письма печатаются в лог (только development) |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | логин SMTP; для Gmail нужен App Password (16 символов, требует 2-Step Verification) |
| `MAIL_USE_TLS` / `MAIL_USE_SSL` | STARTTLS на 587 (по умолчанию) или SSL на 465 |
| `MAIL_FROM` | адрес отправителя (по умолчанию `MAIL_USERNAME`) |
| `MAIL_BACKEND` | `smtp` / `console`; в production по умолчанию всегда `smtp` |

Пример для Gmail в `.env`:
```
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USERNAME=uniflow.team@gmail.com
MAIL_PASSWORD=YOUR_16_LETTER_APP_PASSWORD
MAIL_BACKEND=smtp
MAIL_FROM="UniFlow <uniflow.team@gmail.com>"
```
`MAIL_PASSWORD` — это App Password (16 букв), а не обычный пароль Gmail: с обычным паролем Gmail
отвечает `535 Username and Password not accepted`, и при регистрации появляется
«We couldn't send the verification email». Причина видна в `docker compose logs web`.

## Страницы
| URL | Что |
|---|---|
| `/` | главная (публичная): что такое UniFlow, как работает, для кого |
| `/register`, `/login`, `/verify` | регистрация, вход, ввод кода |
| `/welcome` | ознакомительный тур для новых пользователей (показывается один раз, потом доступен из сайдбара) |
| `/app` | рабочее пространство: документы |
| `/profile` | профиль: данные, статистика документов, смена имени и пароля, последние запросы |
| `/requests`, `/requests/new?form=CODE` | US8–US11: мои запросы, проверка и отправка формы с документами |
| `/notifications` | US10: уведомления о смене статуса запросов (значок 🔔 в сайдбаре) |
| `/forms` | US6: поиск формы по описанию, каталог по категориям, скачивание шаблона |
| `/assistant` | US6: чат с AI-ассистентом по процедурам университета |

## US5: краткое summary
- Кнопка **Summarize** доступна только после извлечения текста (документ со статусом `failed` → `422`).
- Summary содержит **3–5 пунктов**, только факты из текста документа, на **языке документа** (кириллица/латиница).
  Ответ LLM, где пунктов меньше трёх, есть выдуманные числа или другой язык, не используется — берётся rule-based summary.
- Текста слишком мало для 3 пунктов → `422` «A summary cannot be generated…».
- AI недоступен полностью → `503` «Summary generation failed. Please try again later.»; ошибка показывается в блоке Summary,
  предыдущее summary не удаляется.
- Summary хранится в таблице `document_summaries` (одно на документ, при повторной генерации заменяется).
  Оригинальный файл (`documents.file_data`) не меняется.

## Миграции
```bash
flask db upgrade                         # применить
flask db migrate -m "add requests table" # после изменения uniflow/models.py
flask db downgrade                       # откатить последнюю
```
Каждую сгенерированную миграцию нужно просмотреть и закоммитить в `migrations/versions/`.

## Seed
`flask seed` (идемпотентно): 8 департаментов (`ADM`, `REG`, `DEAN`, …), аккаунты staff/admin,
каталог форм и база знаний US6 (из `uniflow/knowledge_data.py`, см. ниже).
Через регистрацию можно создать только `student` и `applicant`.
Эти аккаунты сразу подтверждены и не проходят тур. Для разработки, если пароли не заданы: `staff@uniflow.edu / Staff-Password-2026`, `admin@uniflow.edu / Admin-Password-2026`.

## US6: поиск форм и AI-ассистент
**Данные** (`uniflow/knowledge_data.py`) — 14 форм и 15 вопросов-ответов. Это **тестовые данные для демо**:
перед реальным использованием их нужно сверить с офисами SDU (в UI и в каждом шаблоне есть пометка).
Ключевые слова — на английском, русском и казахском. `flask seed` переносит их в таблицы `university_forms`
и `faq_entries` (по `code`: изменённые строки обновляются, удалённые из файла — деактивируются) и генерирует
для каждой формы DOCX-шаблон, который хранится в БД (`file_data`). Чтобы поменять данные — правим файл и
снова запускаем `flask seed`.

**Поиск** (`ai/search.py`, без API и БД): нормализация текста, стоп-слова (RU/KZ/EN), сравнение слов по
общему префиксу (окончания не мешают: «справку» = «справка», но «transfer» ≠ «transcript»), веса полей:
keywords 4, title 3, category 2, description 1, бонус за точное слово и за фразу целиком. Форма попадает в
выдачу, только если запрос совпал с keyword/title/category. Пустой запрос → 400; запрос из одних
«служебных» слов («I need a form») → просьба уточнить; ничего не найдено → сообщение + категории.

**Ассистент** (`ai/assistant.py`):
- **rules** (без ключа): возвращается ответ наиболее подходящей записи базы знаний как есть — ничего не генерируется.
- **llm** (`GEMINI_API_KEY`): Gemini отвечает на языке вопроса **только** по записям базы. Ответ принимается,
  если ссылается на существующие записи и не содержит чисел, которых нет в этих записях; иначе — fallback на rules.
  LLM не может «спрятать» запись, которую нашли правила.
- Вопрос вне темы → `off_topic`; про университет, но ответа в базе нет → `no_answer` (совет обратиться в офис).
- К ответу прикладываются формы из найденной записи (скачать DOCX) и похожие вопросы.
- История чата хранится в `assistant_messages`, у каждого пользователя своя; её можно очистить.

## Деплой: Render + Neon
1. **Neon**: создать проект → скопировать connection string (`postgresql://…?sslmode=require`).
2. **Render** → New → Web Service → репозиторий, Runtime **Docker** (Dockerfile уже есть).
3. Environment: `APP_ENV=production`, `SECRET_KEY` (64 hex-символа), `DATABASE_URL` (строка Neon),
   `SEED_STAFF_PASSWORD`, `SEED_ADMIN_PASSWORD`, при желании `GEMINI_API_KEY`.
4. Deploy. Entrypoint применит миграции и seed, затем gunicorn слушает `$PORT`.
Можно использовать и Render PostgreSQL — достаточно подставить его Internal Database URL.

## AI-архитектура (`ai/`)
| Функция | Возвращает |
|---|---|
| `classify(text)` | `{type, confidence}` (+ `method`) |
| `extract(text, doc_type)` | `{field: {value, state}}` |
| `summarize(text)` | `[bullets]` |

- **rules** (по умолчанию): ключевые слова и regex на RU/KZ/EN. Детерминированно, офлайн, тесты без API-ключа.
- **llm** (если задан `GEMINI_API_KEY`): ответ проверяется; при ошибке API или невалидном ответе — fallback на rules.
  Значения полей, которых нет в тексте документа, отбрасываются; пункты summary с числами, которых нет в тексте, удаляются.
- Уверенность ниже порога → тип `other`. Метод (`rules`/`llm`) сохраняется в БД.
- Summary в режиме rules — экстрактивный: каждый пункт — предложение из самого документа.

Типы: `certificate`, `application_form`, `request`, `transcript`, `id_document`, `internal_form`, `other`.
Тип определяется по ключевым словам на трёх языках; слова из заголовка (первые короткие строки) весят вдвое.
Уверенность = перевес над вторым по счёту типом × объём улик, поэтому длинные документы, где упоминается много
тем, не сваливаются в `other`. Ничья между двумя типами → `other`.
Поля по типам — `ai/schema.py` (`FIELD_SCHEMAS`).

## API
Все ответы JSON, ошибки — `{"error": "..."}`. Всё, кроме auth, требует входа (иначе 401);
чужой документ → 404.

| Метод | URL | Описание |
|---|---|---|
| POST | `/api/register` | `{full_name, email, password, role: student\|applicant}` → 201 + код на почту (вход не выполняется); 400 валидация (студент не с SDU-почтой); 409 email занят; 503 письмо не отправлено |
| POST | `/api/verify-email` | `{email, code}` → 200 и вход; 400 неверный/истёкший код; 429 превышены попытки |
| POST | `/api/resend-code` | `{email}` → 200; 429 слишком рано |
| POST | `/api/login` | `{email, password}` → 200 / 401; 403 `verification_required`, если email не подтверждён |
| POST | `/api/logout` | выход |
| GET | `/api/profile` | пользователь, статистика документов, 5 последних документов |
| PATCH | `/api/profile` | `{full_name}` (email и роль не меняются) |
| POST | `/api/profile/password` | `{current_password, new_password}` |
| POST | `/api/onboarding/complete` | отметить тур пройденным |
| GET | `/api/me` | текущий пользователь |
| POST | `/api/documents` | multipart `file` (PDF/DOCX ≤ 20 MB, проверка сигнатуры) → 201 + классификация + поля |
| GET | `/api/documents?q=` | мои документы, кратко (без текста); `q` — поиск по имени и тексту |
| GET | `/api/documents/<id>` | детали: текст, классификация, поля, summary |
| DELETE | `/api/documents/<id>` | удалить документ и все результаты |
| GET | `/api/documents/<id>/file` | оригинал из БД; браузер без входа → редирект на `/login` |
| PATCH | `/api/documents/<id>/fields` | `{"fields": {"issue_date": "15.09.2026"}}` → state `corrected` (пустое значение → `missing`) |
| POST | `/api/documents/<id>/review` | «Mark as reviewed» |
| POST | `/api/documents/<id>/summary` | создать/пересоздать summary (422, если нет текста) |
| GET | `/api/documents/<id>/summary` | получить summary (404, если ещё нет) |
| GET | `/api/forms?category=` | каталог форм + категории |
| GET | `/api/forms/search?q=` | US6: формы по описанию (до 5, лучшие первыми); 400 пустой/слишком длинный запрос; `results: []` + `message`, если ничего не найдено |
| GET | `/api/forms/<id>` | одна форма |
| GET | `/api/forms/<id>/file` | DOCX-шаблон формы из БД |
| POST | `/api/assistant/ask` | `{question}` → ответ ассистента (`status`: answered / no_answer / off_topic, `sources`, `related`, `forms`); 400 пустой вопрос или > 500 символов |
| GET | `/api/assistant/history` | последние 50 сообщений + примеры вопросов |
| DELETE | `/api/assistant/history` | очистить мой чат |

## Схема БД
```
users ──1:1── email_verifications
users ──< documents ──┬── document_classifications (1:1)
                      ├──< extracted_fields
                      └── document_summaries (1:1)
users ──< assistant_messages
departments ──< university_forms
faq_entries  (form_codes → university_forms.code)
```
- `users`: UUID, `email` UNIQUE + CHECK lower, `role` ENUM(student, applicant, staff, admin), `email_verified_at`, `onboarded_at`.
- `email_verifications`: один активный код на пользователя (UNIQUE user_id), `code_hash`, `expires_at`, `attempts`, `sent_at`.
- `documents`: `file_data` BYTEA (оригинал), `sha256`, `status` ENUM(uploaded, processed, failed), `reviewed_at`; FK ON DELETE CASCADE.
- `document_classifications`: CHECK на допустимые типы и `0 ≤ confidence ≤ 1`.
- `extracted_fields`: UNIQUE(document_id, field_name); CHECK `state <> 'missing' OR value IS NULL` — «missing» не может иметь значение.
- `document_summaries`: `bullets` JSONB.
- `university_forms`: `code` UNIQUE, `keywords` JSONB, DOCX в `file_data` BYTEA; CHECK «есть ссылка или файл»; `is_active`.
- `faq_entries`: `code` UNIQUE, `question`, `answer`, `keywords`/`form_codes` JSONB, `is_active`.
- `assistant_messages`: `role` (user/assistant), `status`, `sources`/`related` JSONB (коды FAQ), `method`.
- Индексы: `ix_users_email`, `ix_documents_user_id`, `ix_assistant_messages_user_created`.

## Структура
```
├── app.py                 # точка входа (flask / gunicorn)
├── config.py              # Development / Testing / Production
├── uniflow/               # Flask-приложение
│   ├── __init__.py        # create_app()
│   ├── models.py          # SQLAlchemy-модели
│   ├── auth.py            # US1
│   ├── documents.py       # US2–US5 API
│   ├── services.py        # конвейер: текст → классификация → поля; summary
│   ├── files.py           # проверка сигнатуры, извлечение текста (в памяти)
│   ├── verification.py    # коды подтверждения email
│   ├── mailer.py          # отправка почты (smtp / console / memory)
│   ├── profile.py         # профиль и онбординг API
│   ├── forms.py           # US6: поиск и скачивание форм
│   ├── chat.py            # US6: API ассистента
│   ├── knowledge.py       # US6: seed форм/FAQ, генерация DOCX
│   ├── knowledge_data.py  # US6: подготовленные формы и вопросы-ответы
│   ├── errors.py, pages.py, cli.py (flask seed)
├── ai/                    # schema, rules, llm, service, search, assistant (fallback + валидация)
├── migrations/            # Alembic
├── templates/, static/    # UI в стиле UniFlow
├── tests/                 # pytest: test_us1…test_us6, verification, profile/onboarding, legacy, platform
├── design/                # исходный макет
├── Dockerfile, docker-compose.yml, docker/
└── .env.example
```

## Дальше (US7–US14)
Smart search, Requests и Workflows отмечены в сайдбаре как «soon». Таблица `departments` и роли staff/admin уже есть.

## US7 — помощь по процедурам (ассистент)
- Ответ берётся из базы знаний `faq_entries`; под ответом — списки **Required documents** и **Steps** (`documents`, `steps`).
- **Уточняющие вопросы** («What documents do I need for it?», «А куда это подавать?», «Ол үшін не керек?»)
  отвечаются по теме последнего ответа (`assistant_messages.context_source`). Контекст: 30 минут, свой у каждого
  пользователя, сбрасывается «Clear chat». Вопрос с новой темой («What about the dormitory?») начинает новую.
- Неизвестный или не университетский вопрос → «I don't have information about this…».

## US8 — отправка запроса
| Метод | URL | Описание |
|---|---|---|
| GET | `/api/requests/requirements?form=CODE` | что нужно приложить (слоты) |
| POST | `/api/requests` | multipart: `form_code`, `comment`, `file:form`, `file:<key>`, `file:extra`… или `doc:<slot>` (id из «My documents») → 201 + подтверждение |
| GET | `/api/requests`, `/api/requests/<id>` | мои запросы / детали |
| GET | `/api/requests/<id>/attachments/<n>` | скачать вложение |

Правила: только после входа, только student/applicant; все обязательные документы формы
(`university_forms.required_documents`, данные — `REQUIRED_DOCUMENTS` в `knowledge_data.py`) + сама форма;
PDF/DOCX/JPG/PNG с проверкой сигнатуры; ≤ 20 МБ на файл, ≤ 10 файлов, ≤ 50 МБ на запрос.
Если хоть одна проверка не прошла — ничего не сохраняется. Таблицы `requests` (номер `REQ-000001`, статус,
офис из формы) и `request_attachments` (файлы в BYTEA, один файл на обязательный слот).

## US9 — проверка недостающей информации
Перед отправкой UniFlow читает заполненную форму (DOCX/PDF) и проверяет каждую строку шаблона
(`university_forms.fields` + общий заголовок + Date): пустые строки, удалённые строки, неверный формат
(email, телефон, Student ID, дата, число копий), приложен шаблон другой формы. Поля с «(optional)»,
«(if any)», «(if known)» можно не заполнять. Нет подписи / другое имя / скан-фото → только предупреждение.
- `POST /api/requests/check` — тот же multipart, что и отправка: все проблемы сразу (`issues`, `warnings`,
  куда уйдёт запрос), ничего не сохраняется. Кнопка **Check before submitting** на `/requests/new`.
- `POST /api/requests` при проблемах в форме → **422** с тем же списком `issues`.
- Логика: `ai/form_check.py` (чистая функция).

## US10 — уведомления
- Каждая смена статуса пишется в `request_status_changes` и создаёт уведомление (`notifications`):
  в приложении (🔔 со счётчиком, страница `/notifications`) и на почту. Ошибка почты не блокирует смену статуса.
- `needs_info` — «Action required», заметка для студента обязательна. Переходы:
  submitted → in_review / needs_info / approved / rejected; approved и rejected — финальные.
- API: `GET /api/notifications`, `GET /api/notifications/unread-count`, `POST /api/notifications/<id>/read`,
  `POST /api/notifications/read-all`; для staff/admin — `PATCH /api/staff/requests/<id или REQ-номер>/status`
  `{"status", "note"}`.
- Пока нет страниц сотрудника (US13), статус для демо меняется командой:
  ```bash
  docker compose exec web flask request-status REQ-000001 in_review
  docker compose exec web flask request-status REQ-000001 needs_info --note "Attach a clearer ID copy"
  ```

## US11 — автоматическая маршрутизация
- Таблица `routing_rules`: приоритет, условия (код формы, категория, ключевые слова) и отдел. Правила
  проверяются по приоритету, срабатывает первое подходящее; если ничего не подошло — `DEFAULT_ROUTE` (REG).
- Seed создаёт правило на каждую форму (её офис) + правила по категориям + правила по содержанию для новой
  формы **GENERAL** («General application», свободное заявление): общежитие → Student Housing, оплата →
  Finance, экзамены → Academic Affairs, армия → Military Department, пароль/аккаунт → IT и т. д. (RU/KZ/EN,
  слова сравниваются по основе).
- Текст для маршрутизации: комментарий + ответы в полях самой формы (общий заголовок с email/телефоном
  не учитывается). Решение сохраняется: `requests.routing_rule_id`, `requests.routing_reason`;
  показывается в подтверждении, в деталях запроса и в предпросмотре проверки.
- Логика: `ai/routing.py` (чистая функция). Правила редактирует администратор — US14.

## US13 и US14

После запуска `docker compose up --build` откройте http://localhost:5000.
Для продолжения работы с БД US12 используйте прежнее имя проекта Docker Compose
(`docker compose -p ИМЯ_ПРОЕКТА up --build`) и прежний локальный файл .env,
если он использовался. При другом имени Compose создаёт отдельный том данных.

* Сотрудник: **Incoming requests** (`/staff/requests`). Отфильтруйте заявки по
  отделу или статусу, откройте заявку по номеру, скачайте вложения или измените
  статус. При выборе Needs information укажите сообщение студенту.
* Администратор: **Document workflows** (`/admin/workflows`). Добавьте правило
  либо откройте существующее. Укажите отдел, приоритет и хотя бы одно условие.
  При совпадении нескольких правил срабатывает первое по приоритету (меньшее
  число раньше), затем по ID. Снятие Active отключает правило. Новый маршрут
  применяется при следующей подаче, ранее назначенные отделы сохраняются.
* Проверка обеих историй: `docker compose run --rm web pytest tests/test_us13_us14_workflows.py`.

## Document analytics

Document administrators can open **Analytics** (/admin/analytics) to view reviewed,
processed documents linked to requests with at least one status change. Date filters
use the processing date, and **Export CSV** downloads the visible period's totals.
The dashboard summarizes counts by detected document type, department, request
status and processing period, plus average upload-to-classification time. Department
and status are attributed from the most recently submitted request using the document.
Current backlog counts submitted, in-review and needs-information requests by department.

## Student administration and request status display

Document administrators can open Students (/admin/students) to search student accounts,
review uploaded documents and submitted requests, and create university student
accounts. Deleting a student requires entering the student's email and removes their
account and related documents, requests and notifications.

Student request details show a clear status explanation for waiting, under review,
action needed, approved and rejected requests. The request history shows office notes
and status changes. Staff can continue to process requests in Incoming requests.

## US15 Semantic search (`/search`, `GET /api/search`)

One search box over public regulations (FAQ), forms and the signed-in user's own
documents. Ranking blends keyword match, a multilingual concept thesaurus
(`ai/thesaurus.py`, EN/RU/KZ) and character n-gram TF-IDF (`ai/semantic.py`), so
"how do I extend my study deadline" finds academic leave, retakes and payment
plans. Results show relevance, an excerpt with marked words and why they matched.
Empty query -> 400 message; no hits -> "No results found"; not logged in -> 401 /
redirect to login. Add words to `CONCEPTS` in `ai/thesaurus.py` to teach it more.
Tests: `tests/test_us15_search.py`, `tests/test_us14_routing_rules.py`.
