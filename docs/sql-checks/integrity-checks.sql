-- ============================================================================
-- QA Arena (v1.3.0): SQL-проверки целостности данных и агрегации (PostgreSQL)
-- ============================================================================

-- 1. Полная сводка: Пользователь -> Герой -> Экипировка (тройной LEFT JOIN)
-- Позволяет увидеть всех зарегистрированных игроков, даже если у них ещё нет героя или вещей.
SELECT
    u.id AS user_id,
    u.username,
    h.id AS hero_id,
    h.nickname,
    h.credits,
    e.item_name,
    e.slot,
    e.armor_bonus
FROM users u
LEFT JOIN heroes h ON u.id = h.user_id
LEFT JOIN equipment e ON h.id = e.hero_id
ORDER BY u.id, h.id;

-- 2. Расчёт суммарной брони каждого героя (GROUP BY + SUM + COALESCE)
-- Проверяет корректность подсчёта бонусов экипировки; для героев без вещей выводит 0 вместо NULL.
SELECT
    h.id,
    h.nickname,
    COALESCE(SUM(e.armor_bonus), 0) AS total_armor
FROM heroes h
LEFT JOIN equipment e ON h.id = e.hero_id
GROUP BY h.id, h.nickname
ORDER BY h.id;

-- 3. Поиск «осиротевших» записей (Orphan Records) в таблице equipment
-- Регрессионная проверка после исправления BUG-003: в здоровой БД запрос возвращает 0 строк.
SELECT
    e.id,
    e.item_name,
    e.hero_id
FROM equipment e
LEFT JOIN heroes h ON e.hero_id = h.id
WHERE h.id IS NULL;
