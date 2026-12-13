# 📋 QA Report: Тестирование стенда QA Arena (v1.3.0 — v1.7.0)

**Стек и инструменты:** FastAPI, PostgreSQL, Redis, Nginx, Chrome DevTools, Live REST Inspector, Swagger UI, Postman, DBeaver, Redis Insight.

## 1. Покрытие функциональных модулей

| Модуль | Эндпоинты | Ключевые проверки | Статус |
| :--- | :--- | :--- | :--- |
| **Auth & RBAC** | `POST /auth/register`, `/login`, `GET /auth/me`, `DELETE /auth/users/{id}` | Выдача JWT, дубликаты логина (`400`), доступ без токена (`401`), каскадное удаление | ✅ Pass |
| **Heroes & Filters** | `POST/GET/PATCH/DELETE /heroes` | Границы никнейма (`3..15`), фильтры `hero_class`, `min_hp`, пагинация `limit/offset`, `Soft Delete` (`deleted_at`) | ✅ Pass |
| **Shop & Economy** | `GET /shop/items`, `POST /heroes/{id}/shop/buy/{item_id}`, `DELETE .../equip/{id}` | Нехватка золота (`400`), занятый слот (`400`), IDOR (`403`), блокировка строки `FOR UPDATE` | ✅ Pass |
| **PvP & Rate Limit** | `POST /arena/fight`, `GET /arena/logs` | Формула брони `max(5, atk - arm)`, запрет атаки себя/своих (`400`), лимит 5 ударов / 10s (`429`) | ✅ Pass |
| **PvE & Cooldowns** | `GET /arena/mobs`, `POST /arena/pve/{mob_id}` | Пошаговый бой, начисление `pve_kills`, кулдаун моба в Redis (`TTL`) и отказ `429 Retry-After` | ✅ Pass |
| **Heal & Revive** | `POST /heroes/{id}/heal`, `POST /heroes/{id}/revive` | Запрет лечения при `100 HP` и `0 HP` (`400`), воскрешение за `75 💰` (`50 HP` + дебаф слабости `30s`) | ✅ Pass |
| **Leaderboard** | `GET /arena/leaderboard` | SQL-агрегация (`JOIN`, `LEFT JOIN`, `SUM`, `COALESCE`), ранжирование и статус `[Архив]` | ✅ Pass |

## 2. Реестр выявленных и исправленных дефектов

| ID | Тип / Severity | Описание дефекта | Причина и исправление | Версия фикса |
| :--- | :--- | :--- | :--- | :--- |
| **SEC-001** | Security / High | **Обход экономики (Logic Flaw):** ручка `POST /heroes/{id}/equip` позволяла создавать вещи с любым `armor_bonus` бесплатно, минуя лавку. | Закрыта legacy-ручка (`403 Forbidden`), покупка разрешена только через `/shop/buy/{item_id}`. | `v1.4.1` |
| **BUG-001** | Backend / High | Риск ухода баланса в минус и перезаписи слота при параллельных запросах покупки. | Добавлены серверные проверки баланса/слота и транзакционная блокировка `SELECT ... FOR UPDATE`. | `v1.6.0` |
| **BUG-002** | Business Logic / Medium | После нокаута (`0 HP`) героя можно было восстановить обычным лечением (`/heal`) без штрафов. | `/heal` ограничен живыми ранеными (`0 < HP < 100`), добавлен `/revive` с дебафом слабости в Redis на `30s`. | `v1.7.0` |
| **BUG-003** | Data / Low | Кириллица в списке Redis `arena:battles` сохранялась в виде unicode-escape (`\u0422...`). | Добавлен параметр `ensure_ascii=False` в `json.dumps()`. | `v1.5.0` |
| **BUG-004** | Frontend UI / Medium | Ручное поле `Item ID` в лавке перекрывало выбор из списка и вызывало повторные ошибки `400 Slot occupied`. | Добавлена автоочистка поля ручного ввода при смене товара в выпадающем списке. | `v1.4.1` |
| **BUG-005** | Frontend Auth / Medium | Вкладка «Мои герои» не фильтровала чужих персонажей из-за отсутствия `user_id` в `localStorage`. | Реализовано декодирование `user_id` напрямую из payload JWT-токена. | `v1.5.0` |
| **BUG-006** | Backend / Medium | В `POST /arena/fight` проверка `HP <= 0` срабатывала раньше Rate Limit, возвращая `400` вместо `429`. | Вызов `enforce_rate_limit()` перенесён выше бизнес-проверок состояния бойцов. | `v1.6.0` |
| **BUG-007** | OpenAPI / Medium | В Swagger UI (`/docs`) параметр `authorization` игнорировался OpenAPI 3.0 (`401 Unauthorized`). | Подключена схема `HTTPBearer`, активировавшая стандартную кнопку **Authorize**. | `v1.6.0` |

## 3. Шпаргалка проверок БД (DBeaver) и Redis

~~sql
-- Сверка брони, статистики и Soft Delete в PostgreSQL
SELECT h.id, h.nickname, h.hero_class, u.username AS owner, h.hp, h.credits,
       h.pvp_wins, h.pve_kills, COALESCE(SUM(e.armor_bonus), 0) AS total_armor, h.deleted_at
FROM heroes h
JOIN users u ON h.owner_id = u.id
LEFT JOIN equipment e ON h.id = e.hero_id
GROUP BY h.id, u.username ORDER BY h.id;
~~

* **Redis ключи:** `LIST arena:battles` (последние 20 боёв), `LIST hero_purchases:{id}` (`TTL 3600s`), `STRING mob_cooldown:{hero_id}:{mob_id}` (`TTL 15/30/60s`), `STRING debuff:weakness:{id}` (`TTL 30s`), `STRING rate:fight:{id}` (`TTL 10s`).
