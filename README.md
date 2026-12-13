# ⚔️ QA Arena (v1.7.0)

Интерактивный микросервисный тестовый стенд с клиент-серверной архитектурой в стиле RPG, созданный для практики функционального и интеграционного тестирования (**Web UI, REST API, SQL/DBeaver, Redis, OpenAPI/Swagger, Postman**).

## 🏗 Архитектура стенда

| Сервис | Технология | Порт | Назначение |
| :--- | :--- | :--- | :--- |
| **qa-frontend** | HTML5 / Vanilla JS / Nginx | `8080` | Веб-интерфейс стенда со встроенным **Live REST Inspector** |
| **auth-hero** | Python 3.11 / FastAPI / SQLAlchemy | `8000` | REST API авторизации (JWT), героев, лавки, PvP/PvE-арены и лидерборда (`/docs`) |
| **qa-postgres** | PostgreSQL 15 | `5432` | Реляционная БД (`users`, `heroes`, `equipment`), блокировки `FOR UPDATE`, `Soft Delete` |
| **qa-redis** | Redis 7 + Redis Insight | `6379` / `5540` | Логи боёв (`LIST`), покупки, кулдауны PvE (`TTL`), дебафы и Rate Limiting (`429`) |

## 🎮 Ключевая бизнес-логика (v1.7.0)

* **Авторизация и RBAC:** регистрация и вход по JWT (`Bearer`), защита от IDOR (`403 Forbidden`).
* **Герои и фильтрация:** классы `warrior` (25 ATK), `rogue` (30 ATK), `mage` (35 ATK); фильтры `GET /heroes` (`hero_class`, `min_hp`, `limit`, `offset`); `Soft Delete` через `deleted_at`.
* **Экономика и лавка:** покупка экипировки с блокировкой строки (`SELECT ... FOR UPDATE`), контроль уникальности слотов и баланса золота.
* **PvP и Rate Limiting:** расчёт урона `max(5, base_attack - total_armor)`, награды за удары (`+15 💰`) и нокауты (`+100 💰`), спам-защита через Redis (`5 hits / 10s` → `429`).
* **PvE-охота и дебафы в Redis:** каталог мобов (`GET /arena/mobs`) с таймером возрождения (`TTL`), разделение лечения (`POST /heroes/{id}/heal` при `0 < HP < 100`) и воскрешения (`POST /heroes/{id}/revive` при `0 HP` с дебафом `debuff:weakness:{id}` на `30s`, режущим урон вдвое).
* **Зал славы (Leaderboard):** SQL-аналитика (`JOIN`, `LEFT JOIN`, `GROUP BY`, `COALESCE`) по формуле `pvp_wins * 3 + pve_kills`.

## 🚀 Быстрый запуск и артефакты

```bash
git clone https://github.com/Desfegold/qa-arena.git && cd qa-arena
docker compose up -d --build
```

* **Web UI:** `http://localhost:8080` | **Swagger UI:** `http://localhost:8000/docs` | **Redis Insight:** `http://localhost:5540`
* [`QA_REPORT.md`](./QA_REPORT.md) - тест-отчёт, реестр дефектов (`SEC-001`, `BUG-001`..`BUG-007`), SQL и Redis чек-листы.
* [`docs/qa-arena.postman_collection.json`](./docs/qa-arena.postman_collection.json) - коллекция запросов Postman v2.1.
* [`docs/integrity-checks.sql`](./docs/integrity-checks.sql) - SQL-запросы для проверки целостности данных в PostgreSQL.
