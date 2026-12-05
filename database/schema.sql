-- NEURALNEXUS SQLite schema  (v1, owned by Dev C)
-- Conventions
--   * TIME ZONE: every date and timestamp is Asia/Kolkata (IST, UTC+05:30).
--     SQLite has no time-zone database, so "now in Asia/Kolkata" is written as
--         datetime('now', '+5 hours', '+30 minutes')      -- current IST timestamp
--         date('now', '+5 hours', '+30 minutes')          -- today's IST date
--     This is exact: Asia/Kolkata is a fixed UTC+05:30 offset with no daylight saving.
--     'localtime' is never used, so results don't depend on the server's own time zone.
--   * Dates are TEXT 'YYYY-MM-DD'; timestamps are TEXT 'YYYY-MM-DD HH:MM:SS' (Asia/Kolkata).
--   * meal_type is always one of 'breakfast' | 'lunch' | 'dinner'.
--   * Weeks start on Monday; week_start is that Monday's date.
--   * Booleans are INTEGER 0/1.
--   * The app must run  PRAGMA foreign_keys = ON  on every connection (app/db.py does this).

PRAGMA foreign_keys = ON;

DROP VIEW  IF EXISTS v_submitted_plan_items;
DROP VIEW  IF EXISTS v_meal_outcomes;
DROP VIEW  IF EXISTS v_daily_collection_counts;
DROP TABLE IF EXISTS forecasts;
DROP TABLE IF EXISTS meal_preparations;
DROP TABLE IF EXISTS meal_collections;
DROP TABLE IF EXISTS qr_tokens;
DROP TABLE IF EXISTS meal_plan_items;
DROP TABLE IF EXISTS meal_plans;
DROP TABLE IF EXISTS staff_users;
DROP TABLE IF EXISTS students;
DROP TABLE IF EXISTS dataset_info;

-- 0. Dataset label ----------------------------------------------------------------
-- Exactly one row. 'real' for the canteen's database. The demo seed script must set it to
-- 'demo' before inserting any fake history, and the UI shows a DEMO DATA banner when it is.
-- Fake history is never mixed into a 'real' database.

CREATE TABLE dataset_info (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    dataset_kind    TEXT    NOT NULL DEFAULT 'real' CHECK (dataset_kind IN ('real', 'demo')),
    labelled_at     TEXT    NOT NULL DEFAULT (datetime('now', '+5 hours', '+30 minutes'))
);
INSERT INTO dataset_info (id) VALUES (1);

-- 1. People -------------------------------------------------------------------

CREATE TABLE students (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    usn             TEXT    NOT NULL UNIQUE,          -- University Seat Number: unique student ID, used to log in
    full_name       TEXT    NOT NULL,
    email           TEXT    NOT NULL UNIQUE,
    password_hash   TEXT    NOT NULL,                 -- werkzeug.security.generate_password_hash
    department      TEXT,
    hostel          TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at      TEXT    NOT NULL DEFAULT (datetime('now', '+5 hours', '+30 minutes'))
);

CREATE TABLE staff_users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT    NOT NULL UNIQUE,
    full_name       TEXT    NOT NULL,
    password_hash   TEXT    NOT NULL,
    role            TEXT    NOT NULL DEFAULT 'staff' CHECK (role IN ('staff', 'manager')),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at      TEXT    NOT NULL DEFAULT (datetime('now', '+5 hours', '+30 minutes'))
);

-- 2. Weekly meal plans (optional per student) ----------------------------------
-- One header row per student per week, one item per (date, meal).
-- A missing item means "no answer", which is NOT the same as will_attend = 0.
--
-- ONE-TIME SUBMISSION, LOCKED IMMEDIATELY. The submit service runs exactly this, in ONE
-- transaction (BEGIN IMMEDIATE ... COMMIT; any error -> ROLLBACK, nothing is saved):
--   1. INSERT INTO meal_plans (student_id, week_start)            -- status = 'pending'
--   2. INSERT INTO meal_plan_items (...) for every meal choice
--   3. UPDATE meal_plans SET status = 'submitted', submitted_at = datetime('now', '+5 hours', '+30 minutes')
-- A 'pending' plan therefore exists only inside that transaction. The triggers below make
-- 'submitted' final: no new items, no updates, no deletes. Only submitted plans are ever read
-- by forecasting or reports (use v_submitted_plan_items).
-- Students are deactivated, never deleted, so there is no cascade from students.

CREATE TABLE meal_plans (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id      INTEGER NOT NULL REFERENCES students(id),
    week_start      TEXT    NOT NULL,                 -- a Monday after today, Asia/Kolkata (enforced below)
    status          TEXT    NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'submitted')),
    created_at      TEXT    NOT NULL DEFAULT (datetime('now', '+5 hours', '+30 minutes')),
    submitted_at    TEXT,                              -- set in step 3; NULL while pending
    CHECK ((status = 'submitted') = (submitted_at IS NOT NULL)),
    UNIQUE (student_id, week_start)
);

CREATE TABLE meal_plan_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    -- CASCADE only matters for a pending plan; deleting a submitted plan is blocked below.
    meal_plan_id    INTEGER NOT NULL REFERENCES meal_plans(id) ON DELETE CASCADE,
    meal_date       TEXT    NOT NULL,
    meal_type       TEXT    NOT NULL CHECK (meal_type IN ('breakfast', 'lunch', 'dinner')),
    will_attend     INTEGER NOT NULL CHECK (will_attend IN (0, 1)),
    UNIQUE (meal_plan_id, meal_date, meal_type)
);
CREATE INDEX idx_plan_items_meal ON meal_plan_items (meal_date, meal_type, will_attend);

-- Plan headers: must start pending, for a Monday after today's Asia/Kolkata date.
CREATE TRIGGER trg_meal_plans_insert BEFORE INSERT ON meal_plans
BEGIN
    -- Also stops INSERT OR REPLACE from silently swapping out a submitted plan.
    SELECT RAISE(ABORT, 'plan_already_submitted')
     WHERE EXISTS (SELECT 1 FROM meal_plans
                    WHERE student_id = NEW.student_id AND week_start = NEW.week_start);
    SELECT RAISE(ABORT, 'plan_must_start_pending')
     WHERE NEW.status <> 'pending' OR NEW.submitted_at IS NOT NULL;
    SELECT RAISE(ABORT, 'not_a_monday')
     WHERE date(NEW.week_start) IS NOT NEW.week_start
        OR strftime('%w', NEW.week_start) <> '1';
    SELECT RAISE(ABORT, 'week_already_started')
     WHERE NEW.week_start <= date('now', '+5 hours', '+30 minutes');   -- today in Asia/Kolkata
END;

-- The only allowed update: pending -> submitted, once, with nothing else changing,
-- and only if the plan has at least one item.
CREATE TRIGGER trg_meal_plans_update BEFORE UPDATE ON meal_plans
BEGIN
    SELECT RAISE(ABORT, 'plan_locked: submitted meal plans cannot be changed')
     WHERE OLD.status = 'submitted';
    SELECT RAISE(ABORT, 'plan_update_not_allowed: only pending -> submitted is permitted')
     WHERE NEW.status <> 'submitted'
        OR NEW.id IS NOT OLD.id
        OR NEW.student_id IS NOT OLD.student_id
        OR NEW.week_start IS NOT OLD.week_start
        OR NEW.created_at IS NOT OLD.created_at;
    SELECT RAISE(ABORT, 'plan_empty: a plan needs at least one meal choice')
     WHERE NOT EXISTS (SELECT 1 FROM meal_plan_items WHERE meal_plan_id = OLD.id);
END;

CREATE TRIGGER trg_meal_plans_no_delete BEFORE DELETE ON meal_plans
WHEN OLD.status = 'submitted'
BEGIN SELECT RAISE(ABORT, 'plan_locked: submitted meal plans cannot be deleted'); END;

-- Plan items: only into a pending plan, and only for dates inside the plan's week.
CREATE TRIGGER trg_plan_items_insert BEFORE INSERT ON meal_plan_items
BEGIN
    SELECT RAISE(ABORT, 'plan_locked: cannot add items to a submitted meal plan')
      FROM meal_plans p WHERE p.id = NEW.meal_plan_id AND p.status = 'submitted';
    SELECT RAISE(ABORT, 'meal_date_outside_plan_week')
      FROM meal_plans p
     WHERE p.id = NEW.meal_plan_id
       AND (date(NEW.meal_date) IS NOT NEW.meal_date
            OR NEW.meal_date < p.week_start
            OR NEW.meal_date > date(p.week_start, '+6 days'));
END;

CREATE TRIGGER trg_plan_items_no_update BEFORE UPDATE ON meal_plan_items
WHEN (SELECT status FROM meal_plans WHERE id = OLD.meal_plan_id) = 'submitted'
  OR NEW.meal_plan_id IS NOT OLD.meal_plan_id
BEGIN SELECT RAISE(ABORT, 'plan_locked: submitted meal plan items cannot be changed'); END;

CREATE TRIGGER trg_plan_items_no_delete BEFORE DELETE ON meal_plan_items
WHEN (SELECT status FROM meal_plans WHERE id = OLD.meal_plan_id) = 'submitted'
BEGIN SELECT RAISE(ABORT, 'plan_locked: submitted meal plan items cannot be deleted'); END;

-- 3. QR tokens -------------------------------------------------------------------
-- The QR image encodes only `token`. Regenerating revokes the old token.

CREATE TABLE qr_tokens (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id      INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    token           TEXT    NOT NULL UNIQUE,          -- secrets.token_urlsafe(24)
    issued_at       TEXT    NOT NULL DEFAULT (datetime('now', '+5 hours', '+30 minutes')),
    revoked_at      TEXT                               -- NULL = active
);
-- At most one active token per student.
CREATE UNIQUE INDEX uq_qr_one_active ON qr_tokens (student_id) WHERE revoked_at IS NULL;

-- 4. Meal collections (written by the canteen scanner) ----------------------------

CREATE TABLE meal_collections (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id      INTEGER NOT NULL REFERENCES students(id),
    meal_date       TEXT    NOT NULL,
    meal_type       TEXT    NOT NULL CHECK (meal_type IN ('breakfast', 'lunch', 'dinner')),
    collected_at    TEXT    NOT NULL DEFAULT (datetime('now', '+5 hours', '+30 minutes')),
    qr_token_id     INTEGER REFERENCES qr_tokens(id),
    scanned_by      INTEGER REFERENCES staff_users(id),
    voided_at       TEXT,                              -- set when staff undo a mistaken scan
    voided_by       INTEGER REFERENCES staff_users(id)
);
-- A student can collect each meal once; voided rows don't count.
CREATE UNIQUE INDEX uq_collection_once
    ON meal_collections (student_id, meal_date, meal_type) WHERE voided_at IS NULL;
CREATE INDEX idx_collections_meal ON meal_collections (meal_date, meal_type);

-- 5. Daily preparation records (entered by canteen staff) -------------------------
-- Quantities are in servings so they compare directly with collection counts.

CREATE TABLE meal_preparations (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    meal_date           TEXT    NOT NULL,
    meal_type           TEXT    NOT NULL CHECK (meal_type IN ('breakfast', 'lunch', 'dinner')),
    servings_prepared   INTEGER NOT NULL CHECK (servings_prepared >= 0),
    servings_leftover   INTEGER CHECK (servings_leftover >= 0),  -- filled after service; NULL until then
    menu_notes          TEXT,
    recorded_by         INTEGER REFERENCES staff_users(id),
    created_at          TEXT    NOT NULL DEFAULT (datetime('now', '+5 hours', '+30 minutes')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now', '+5 hours', '+30 minutes')),
    UNIQUE (meal_date, meal_type)
);

-- 6. Forecasts --------------------------------------------------------------------
-- One row per meal (breakfast, lunch and dinner forecast separately). Inputs are stored for
-- explainability.
-- IMMUTABILITY: a forecast may be generated and regenerated (overwritten) only while its
-- meal_date is later than today in Asia/Kolkata. From 00:00 IST on the meal date onwards it
-- is frozen: the triggers after this table reject inserting, regenerating (update or
-- INSERT OR REPLACE), and deleting it, so historical forecasts are never rewritten.
--   show_rate  : planned-yes show-up rate over the previous 8 same-weekday same-meal occurrences
--   baseline   : mean collections over the previous 4 same-weekday same-meal occurrences
-- The two windows are intentionally different.

CREATE TABLE forecasts (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    meal_date           TEXT    NOT NULL,
    meal_type           TEXT    NOT NULL CHECK (meal_type IN ('breakfast', 'lunch', 'dinner')),
    planned_yes_count   INTEGER NOT NULL,             -- students whose plan says will_attend = 1
    show_rate           REAL    NOT NULL,             -- historical P(collect | planned yes), 8-week window
    show_rate_source    TEXT    NOT NULL CHECK (show_rate_source IN
                            ('historical', 'default_fallback', 'demo_history')),
                            -- default_fallback: too little history, configured DEFAULT_SHOW_RATE used
                            -- demo_history: computed from a database labelled 'demo' in dataset_info
    predicted_count     INTEGER NOT NULL,             -- round(planned_yes_count * show_rate); no walk-in term
    baseline_count      REAL    NOT NULL,             -- mean collections, previous 4 same weekday + meal
    history_samples     INTEGER NOT NULL DEFAULT 0,   -- past meals used for show_rate; low = low confidence
    model_version       TEXT    NOT NULL DEFAULT 'v1',
    generated_at        TEXT    NOT NULL DEFAULT (datetime('now', '+5 hours', '+30 minutes')),
    UNIQUE (meal_date, meal_type)
);

-- Generating a forecast for a meal date that has already started (today or earlier, IST).
-- Also stops INSERT OR REPLACE from swapping out a frozen forecast.
CREATE TRIGGER trg_forecasts_insert BEFORE INSERT ON forecasts
WHEN NEW.meal_date <= date('now', '+5 hours', '+30 minutes')
BEGIN SELECT RAISE(ABORT, 'forecast_frozen: cannot generate a forecast on or after its meal date'); END;

-- Regenerating (overwriting) a frozen forecast, or moving a row onto a frozen date.
CREATE TRIGGER trg_forecasts_update BEFORE UPDATE ON forecasts
WHEN OLD.meal_date <= date('now', '+5 hours', '+30 minutes')
  OR NEW.meal_date <= date('now', '+5 hours', '+30 minutes')
BEGIN SELECT RAISE(ABORT, 'forecast_frozen: forecasts cannot be changed on or after their meal date'); END;

CREATE TRIGGER trg_forecasts_delete BEFORE DELETE ON forecasts
WHEN OLD.meal_date <= date('now', '+5 hours', '+30 minutes')
BEGIN SELECT RAISE(ABORT, 'forecast_frozen: forecasts cannot be deleted on or after their meal date'); END;

-- 7. Read-only views used by forecasting and reports --------------------------------

-- The only way forecasting and reports should read plans: submitted plans only.
CREATE VIEW v_submitted_plan_items AS
SELECT p.student_id, p.week_start, p.submitted_at,
       i.meal_date, i.meal_type, i.will_attend
FROM meal_plans p
JOIN meal_plan_items i ON i.meal_plan_id = p.id
WHERE p.status = 'submitted';

CREATE VIEW v_daily_collection_counts AS
SELECT meal_date,
       meal_type,
       CAST(strftime('%w', meal_date) AS INTEGER) AS weekday,   -- 0 = Sunday
       COUNT(*) AS collected_count
FROM meal_collections
WHERE voided_at IS NULL
GROUP BY meal_date, meal_type;

-- Everything known about a served meal: forecast, baseline, actual and waste.
CREATE VIEW v_meal_outcomes AS
SELECT p.meal_date,
       p.meal_type,
       p.servings_prepared,
       p.servings_leftover,
       COALESCE(c.collected_count, 0)                         AS collected_count,
       f.predicted_count,
       f.baseline_count,
       f.planned_yes_count,
       p.servings_prepared - COALESCE(c.collected_count, 0)   AS surplus_vs_collected
FROM meal_preparations p
LEFT JOIN v_daily_collection_counts c
       ON c.meal_date = p.meal_date AND c.meal_type = p.meal_type
LEFT JOIN forecasts f
       ON f.meal_date = p.meal_date AND f.meal_type = p.meal_type;
