# Консолидация версий UniFlow (STEP 0, 01.11.2026)

## Исходные архивы (не изменялись)
| Архив | Даты файлов | Содержимое |
|---|---|---|
| `UNIFLOW_US6_clean.zip` | 04.10 – 18.10 | база 04.10 + **US6/US7**: поиск форм, база знаний, AI-ассистент, миграция `0003_forms_assistant`, тесты `test_us6_*`. Без `.env` |
| `UNIFLOW (5).zip` | 11.10 – 12.10 | база 04.10 + **исправление почты** (`mailer.py`), **улучшенный классификатор** (`ai/rules.py`), миграции `0003_report_type → 0004 → 0005_seven_types`, тесты `test_mailer`, `test_classifier_rules`. Содержит `.env` с паролем |
| `UNIFLOW (6).zip` | то же, перепаковано 01.11 | **код идентичен (5)**; отличается только `.env` (другой Gmail-аккаунт, пароль в формате App Password) + пустой файл `environment` |

Стек во всех версиях одинаковый: Flask 3 + Flask-SQLAlchemy + Alembic + PostgreSQL 16, vanilla JS, pytest, Docker Compose.

## Вывод
Это две **параллельные ветки** от общей базы 04.10, а не «старая/новая» версия.
Изменения не пересекаются: каждый общий файл изменён только в одной ветке
(проверено: в US6_clean файлы `mailer.py`, `rules.py`, `.env.example`, `test_us3_classify.py`,
`factories.py` остались с датой 04.10, а в (5) — без изменений файлы, куда US6 добавил код).

## Решения
- **База:** `UNIFLOW_US6_clean` (больше функциональности, все изменения US6 — чистые добавления).
- **Перенесено из (5)/(6):** `uniflow/mailer.py`, `ai/rules.py`, `.env.example`, `tests/test_us3_classify.py`,
  `tests/factories.py`, `tests/test_mailer.py`, `tests/test_classifier_rules.py`, миграции 0003–0005.
- **README:** взят из US6_clean + два раздела из (5) (App Password для Gmail, описание классификатора).
- **Конфликт миграций (две головы Alembic от `0002_verification`):** добавлена пустая merge-миграция
  `0006_merge_heads` (`down_revision = ("0005_seven_types", "0003_forms_assistant")`).
  История не переписывалась, поэтому БД, уже обновлённые до любой из веток, мигрируют без ошибок.
  Ветки трогают разные таблицы; 0005 возвращает схему к исходным 7 типам.
- **`.env` не включён** в каноническую версию и в Git. Пустой файл `environment` из (6) отброшен.

## Требует ручной проверки
1. **Почта.** В `.env` из (5) и в файлах проекта — обычный пароль Gmail: Gmail его отклоняет (`535`),
   поэтому коды не приходят. В (6) — значение формата App Password; оно нужно в `.env`.
   Пароли попали в архивы — их стоит **сменить/отозвать** и больше не передавать в zip.
2. `MAIL_FROM` должен быть `UniFlow <адрес@gmail.com>` (новый `mailer.py` чинит и вариант без скобок).
3. `SECRET_KEY` пуст во всех `.env` → `flask run` без Docker не стартует (в Docker есть dev-fallback).
4. Данные US6 (`knowledge_data.py`, 14 форм / 15 FAQ) — демо, сверить с офисами SDU.

## Проверка
Выполнено в песочнице без сети и без PostgreSQL:
- компиляция всех `.py`, парсинг всех Jinja-шаблонов, `node --check` для всех JS — ОК;
- все `url_for(...)` в шаблонах указывают на существующие view;
- граф миграций: одна голова `0006_merge_heads`;
- DB-независимые тесты (`test_us6_search`, `test_classifier_rules`, `test_mailer`): **45 passed, 0 failed**.

Не проверено здесь (нужны PostgreSQL и пакеты): `flask db upgrade`, регистрация/вход, полный `pytest`.
Выполнить локально:
```bash
docker compose up --build            # миграции + seed выполняются автоматически
docker compose run --rm web pytest
```
