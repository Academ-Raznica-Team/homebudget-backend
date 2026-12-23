# HomeBudget Backend

Серверная часть HomeBudget: FastAPI, SQLAlchemy, PostgreSQL и Alembic.

[Проектная документация](https://github.com/Academ-Raznica-Team/homebudget-docs) · [Frontend](https://github.com/Academ-Raznica-Team/homebudget-frontend)

## Локальный запуск

Требуется Python 3.11+ и работающий Docker с Docker Compose.

1. В корне репозитория создай виртуальное окружение и установи зависимости:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

   В PowerShell вместо активации можно выполнять команды через `.\.venv\Scripts\python.exe`.

2. Скопируй `.env.example` в `.env`, задай локальный пароль PostgreSQL и сгенерируй секрет JWT:

   ```bash
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

   Вставь результат в JWT_SECRET_KEY. Не публикуй .env. Если база уже создана, сохрани её действующий пароль.

3. Запусти PostgreSQL и примени миграции:

   ```bash
   docker compose up -d --wait
   python -m alembic upgrade head
   ```

4. Запусти API:

   ```bash
   python -m uvicorn app.main:app --reload
   ```

Swagger: http://localhost:8000/docs

## Авторизация и профиль

- POST /api/v1/auth/register — регистрация (JSON name, email, password; не менее 12 символов в пароле).
- POST /api/v1/auth/login — вход (JSON email, password); устанавливает cookie homebudget_session (HttpOnly) и homebudget_csrf, возвращает csrf_token.
- GET /api/v1/users/me — собственный профиль.
- PATCH /api/v1/users/me — обновление имени и/или email. Для смены email нужен current_password. Требуется заголовок X-CSRF-Token со значением из login или cookie homebudget_csrf.
- POST /api/v1/auth/logout — выход, с тем же заголовком X-CSRF-Token.

Cookie с JWT имеет ограниченный срок действия. Выход удаляет cookie из браузера, но не отзывает отдельную украденную копию токена на сервере. Используй COOKIE_SECURE=true при развёртывании через HTTPS и явно настрой ALLOWED_ORIGINS для внешнего адреса. Локальный HTTP-режим предназначен только для разработки. Ограничение частоты попыток входа и серверный отзыв токенов не входят в текущий учебный этап.

## Тесты

При работающей локальной БД с применёнными миграциями:

```bash
python -m unittest discover -s tests -v
```

Интеграционные тесты используют отдельную транзакцию с откатом. Запускай их только на локальной базе разработки.

## Домохозяйства и приглашения

- `/api/v1/households` — GET, POST; список доступных и создание пространства.
- `/api/v1/households/{household_id}` — GET, PATCH, DELETE; изменение и удаление доступны владельцу.
- `/api/v1/households/{household_id}/members` — список активных участников.
- `DELETE /api/v1/households/{household_id}/members/{member_id}` — исключение участника владельцем.
- `DELETE /api/v1/households/{household_id}/members/me` — добровольный выход участника.
- `POST /api/v1/households/{household_id}/invitations` — приглашение по email зарегистрированного пользователя на 7 дней.
- `GET /api/v1/invitations` — входящие приглашения.
- `POST /api/v1/invitations/{invitation_id}/accept` и `/decline` — принять или отклонить.

Все изменяющие маршруты требуют cookie авторизации и заголовок `X-CSRF-Token`. Чужие домохозяйства и приглашения возвращают 404. Исключение и выход деактивируют членство, сохраняя историю операций. Удаление домохозяйства удаляет его данные; интерфейс должен запрашивать подтверждение.

## Финансовые справочники

Относительно `/api/v1/households/{household_id}`:

- `/accounts` — GET, POST; `/accounts/{account_id}` — GET, PATCH. Типы CASH, BANK, CARD, SAVINGS. Денежные суммы передаются строками, например `"1500.00"`. Баланс вычисляется из истории. `include_archived=true` включает архивные счета в список.
- `/categories` — GET, POST; `/categories/{category_id}` — GET, PATCH. Типы INCOME и EXPENSE, фильтры `type` и `include_archived`.
- `/counterparties` — GET, POST; `/counterparties/{counterparty_id}` — GET, PATCH, DELETE. Контрагента с историей удалить нельзя.

Справочники доступны для просмотра активным участникам, изменяются только владельцем. Все изменяющие маршруты требуют X-CSRF-Token. Для архивирования или восстановления счёта/категории используется PATCH с is_archived=true/false. Начальный остаток нельзя менять после появления операций, а тип используемой категории менять нельзя. Активные регулярные платежи и финансовые цели препятствуют архивированию связанных ресурсов.
