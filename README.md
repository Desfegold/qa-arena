# ⚔️ QA Arena (`v1.3.0`)

Интерактивный тестовый стенд с клиент-серверной архитектурой в стиле RPG, созданный для практики ручного и технического тестирования (Web UI, REST API, SQL, кэширование, диагностика инфраструктуры).

---

## 🏗️ Архитектура стенда

Проект упакован в `Docker Compose` и включает 4 взаимосвязанных сервиса:

```text
[ Browser / Postman / DevTools ]
               │
               ▼ (HTTP :8080)
     [ qa-frontend (Nginx) ]  ──► Одностраничный интерфейс (HTML / CSS / JS)
               │
               ▼ (REST API :8000)
     [ auth-hero (FastAPI) ]  ──► Бизнес-логика, JWT-авторизация, Swagger UI
        │               │
        ▼               ▼
 [ PostgreSQL ]     [ Redis ]
 (Хранение БД)   (Сессии и кэш)
````

#### Стек технологий

- **Backend:** Python 3, FastAPI, Pydantic, SQLAlchemy / Psycopg2, JWT (`PyJWT` / `python-jose`).
    
- **Frontend:** Vanilla JS, HTML5, CSS3, Nginx (`nginx:alpine`).
    
- **Database & Cache:** PostgreSQL (таблицы `users`, `heroes`, `equipment`), Redis (хранение активных сессий с TTL).
    
- **Инфраструктура и инструменты:** Linux, Docker, Docker Compose, DBeaver, Redis Insight, Chrome DevTools, Postman.
    

#### 🚀 Быстрый запуск

1. Клонировать репозиторий:
    
    Bash
    
    ```
    git clone [https://github.com/Desfegold/qa-arena.git](https://github.com/Desfegold/qa-arena.git)
    cd qa-arena
    ```
    
2. Поднять контейнеры в фоновом режиме:
    
    Bash
    
    ```
    docker compose up -d --build
    ```
    
3. Точки доступа после запуска:
    
    - **Web-интерфейс:** `http://localhost:8080/`
        
    - **Swagger UI (документация API):** `http://localhost:8000/docs`
        
    - **PostgreSQL:** порт `5432` (база `qa_arena`)
        
    - **Redis:** порт `6379`
        

#### 🧪 Что протестировано в версии `v1.3.0`

- **Аутентификация и управление сессиями:** регистрация (`POST /auth/register`), вход с выдачей JWT-токена (`POST /auth/login`), каскадное удаление аккаунта (`DELETE /auth/users/{user_id}`) с очисткой связанных данных в PostgreSQL и ключей в Redis.
    
- **CRUD персонажей и экипировки:** создание героя с валидацией граничных значений (`3–15` символов, `422 Unprocessable Entity` vs `400 Bad Request`), надевание и снятие предметов по слотам.
    
- **Безопасность (IDOR):** проверка прав доступа при изменении, экипировке и удалении чужих персонажей и аккаунтов (`403 Forbidden`).
    
- **Целостность данных (SQL):** проверка связей между таблицами `users`, `heroes` и `equipment` через `LEFT JOIN`, контроль отсутствия «осиротевших» записей (_Orphan Records_).
    

#### 📂 Структура артефактов тестирования

- `/docs/bug-reports/` — оформленные баг-репорты по найденным и исправленным дефектам стенда (`v1.2.0` → `v1.3.0`).
    
- `/docs/sql-checks/` — SQL-запросы для проверки целостности данных в PostgreSQL.
    
- `/docs/postman/` — коллекция запросов для тестирования API.
    

````
