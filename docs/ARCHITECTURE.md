# NEURALNEXUS: Backend Architecture

NEURALNEXUS forecasts how many servings a college canteen should prepare for each meal
(breakfast, lunch, dinner) to cut food waste. Students optionally tell the canteen in advance
which meals they will eat; the canteen scans a QR code when a meal is collected; the system
learns how reliable plans are and forecasts demand.

Read this document first. Then read `API.md` (the contract between frontend and backend)
and `TEAM_GUIDE.md` (who owns what and how to work together).

---

## 1. Big picture

```
 ┌──────────────────────┐          ┌──────────────────────┐
 │  Student portal      │          │  Canteen portal      │
 │  HTML + CSS + JS     │          │  HTML + CSS + JS     │
 │  register, plan, QR  │          │  scan, prep, reports │
 └─────────┬────────────┘          └──────────┬───────────┘
           │   fetch() JSON over /api/*  (session cookie)
           ▼                                   ▼
 ┌───────────────────────────────────────────────────────────┐
 │ Flask app (app factory)                                   │
 │                                                           │
 │  Blueprints (HTTP layer: parse, validate, auth, respond)  │
 │   /api/auth   /api/student   /api/canteen   /api/forecast │
 │                                                           │
 │  Services (business rules, no Flask request objects)      │
 │   qr_service   meal_window   forecast_service             │
 │   baseline_service                                        │
 │                                                           │
 │  db.py (one sqlite3 connection per request, Row factory)  │
 └─────────────────────────┬─────────────────────────────────┘
                           ▼
                 SQLite: instance/neuralnexus.db
                 schema: database/schema.sql
```

**Three layers, one direction of dependency:** blueprints call services, services call
`db.get_db()`. Services never import `flask.request`, so they can be unit-tested and reused
by CLI commands (e.g. a nightly `flask generate-forecasts`).

**Pages vs API.** Flask serves the HTML pages from `app/templates/` (thin shells extending
`shared/base.html`). All data moves through the JSON API, called from `app/static/js/`
via the single helper `shared/api.js`. This keeps the frontend plain HTML/CSS/JS while the
backend stays testable as an API.

---

## 2. Folder structure

```
neuralnexus/
├── run.py                     # dev entry point
├── requirements.txt           # Flask, qrcode[pil], pytest
├── app/
│   ├── __init__.py            # create_app(): config, db, blueprints
│   ├── config.py              # meal windows, forecast knobs
│   ├── db.py                  # get_db(), init-db and create-staff CLI commands
│   ├── errors.py              # shared JSON error format
│   ├── auth_utils.py          # @login_required(role) decorator
│   ├── blueprints/
│   │   ├── auth/routes.py     # /api/auth       (Dev A)
│   │   ├── student/routes.py  # /api/student    (Dev A)
│   │   ├── canteen/routes.py  # /api/canteen    (Dev B)
│   │   └── forecast/routes.py # /api/forecast   (Dev C)
│   ├── services/
│   │   ├── qr_service.py      # issue / resolve / render QR tokens
│   │   ├── meal_window.py     # timestamp -> (meal_date, meal_type)
│   │   ├── forecast_service.py
│   │   └── baseline_service.py
│   ├── templates/{shared,student,canteen}/*.html
│   └── static/{css,js/{shared,student,canteen},vendor}/
├── database/
│   ├── schema.sql             # source of truth for the DB
│   ├── seed.sql               # optional demo rows
│   └── migrations/            # numbered ALTER scripts once real data exists
├── docs/                      # ARCHITECTURE.md, API.md, TEAM_GUIDE.md
├── instance/                  # local DB file + secrets (git-ignored)
├── scripts/seed_demo_data.py  # fake history for exercising forecasts
└── tests/                     # pytest, one file per blueprint
```

Every Python stub currently raises `NotImplementedError`; no application logic exists yet.

---

## 3. Users and authentication

| Role | Table | How the account is created | Logs in with |
|---|---|---|---|
| Student | `students` | Self-registration on the student portal | USN + password |
| Canteen staff / manager | `staff_users` | `flask create-staff <username>` CLI (no public signup) | username + password |

* Passwords are hashed with `werkzeug.security` (ships with Flask).
* Login stores `user_id` and `role` (`student` or `staff`) in Flask's signed session cookie.
* `@login_required("student")` / `@login_required("staff")` guard every non-auth endpoint.
  A student can never reach `/api/canteen/*` or `/api/forecast/*`.
* `manager` is a sub-role of staff reserved for later (e.g. voiding scans, editing past
  preparation records). v1 treats both the same except where API.md says otherwise.

---

## 4. Data model

Full DDL with comments is in `database/schema.sql`. Summary:

| Table | Purpose | Key rule |
|---|---|---|
| `students` | Student accounts | `usn` (University Seat Number), `email` unique |
| `staff_users` | Canteen accounts | role `staff` or `manager` |
| `dataset_info` | One row saying whether this database holds `real` or `demo` data | demo history is never mixed into a real database |
| `meal_plans` | One row per student per week (Monday `week_start`), `status` `pending` → `submitted` | unique (student, week); final once `submitted` |
| `meal_plan_items` | One row per (date, meal) the student answered | `will_attend` 0/1; a missing row means "no answer"; date inside the plan's week; no adds, edits or deletes once the plan is `submitted` |
| `qr_tokens` | Opaque tokens encoded in the QR | at most one active token per student |
| `meal_collections` | One row per scanned meal | a student collects each meal once (voided scans excluded) |
| `meal_preparations` | Servings cooked (and leftover) per meal | unique (date, meal) |
| `forecasts` | Forecast + baseline + the inputs used | unique (date, meal); immutable from the start of its meal date (IST) |

Views:

* `v_submitted_plan_items`: plan items from `submitted` plans only. Forecasting and reports
  read plans through this view, never from the raw tables.
* `v_daily_collection_counts`: actual collections per date and meal, with weekday.
* `v_meal_outcomes`: prepared vs collected vs forecast vs baseline per meal (reporting).

```
students 1──* meal_plans 1──* meal_plan_items
students 1──* qr_tokens
students 1──* meal_collections *──1 staff_users (scanned_by)
staff_users 1──* meal_preparations
forecasts and meal_preparations join to collections on (meal_date, meal_type)
```

Design choices worth knowing:

* **Meal plans are optional, and only "yes" answers drive the forecast.** Students with no
  plan, a "no", or no answer for a meal contribute nothing to predicted demand. "No answer" is
  still stored distinctly from "no" (a missing item vs `will_attend = 0`) for reporting.
* **A submitted plan is final, and the database enforces it.** A plan is written once, in one
  transaction, and then marked `submitted`. From that moment, triggers in `schema.sql` reject
  adding items, changing the plan or its items, and deleting either, so the number the canteen
  cooks against can't drift. See §5.1.
* **Double-scan protection is in the database**, via a partial unique index, not just in
  Python. Two scanners scanning the same student at once cannot create two rows.
* **Scans are voided, not deleted**, so mistakes are auditable and history stays intact.
* **Quantities are in servings**, so prepared, collected and forecast numbers are directly
  comparable. Waste estimate = `servings_prepared − collected_count` (or `servings_leftover`
  when staff record it).
* **Forecast rows store their inputs** (`planned_yes_count`, `show_rate`, `show_rate_source`,
  `history_samples`) so the dashboard can explain every number, including when a fallback was used.

---

## 5. Key flows

### 5.1 Registration and weekly planning (student portal)

1. Student registers → `students` row + first `qr_tokens` row created.
2. Student opens "Plan my week", picks an upcoming week's Monday, ticks yes/no per meal.
3. The page shows a confirmation ("You can't change this plan after submitting"), then calls
   `POST /api/student/meal-plans/<week_start>`.
4. The submit service writes the plan in **one database transaction** (`BEGIN IMMEDIATE` …
   `COMMIT`):
   1. insert the `meal_plans` header (it starts as `status = 'pending'`);
   2. insert every `meal_plan_items` row;
   3. update the header to `status = 'submitted'` and set `submitted_at`.

   If any step fails, the whole transaction is rolled back and nothing is saved, so a
   half-written plan never exists. A `pending` plan is only visible inside that transaction.
5. **The plan is locked the moment it is submitted.** There is no edit, resubmit or withdraw
   endpoint, and the database enforces the same rules even if application code has a bug:

   | Attempt | Database answer |
   |---|---|
   | Add an item to a submitted plan | rejected (`plan_locked`) |
   | Change a submitted plan or any of its items | rejected (`plan_locked`) |
   | Delete a submitted plan or any of its items | rejected (`plan_locked`) |
   | Submit a second plan for the same student and week | rejected (`plan_already_submitted`) |
   | Add a meal choice dated outside the plan's Monday–Sunday week | rejected (`meal_date_outside_plan_week`) |
   | Submit a plan with no meal choices | rejected (`plan_empty`) |

6. **Upcoming weeks only.** `week_start` must be a Monday later than today's **Asia/Kolkata**
   date, otherwise `422 week_already_started` (or `400 not_a_monday`). The API checks this
   first using Asia/Kolkata time; a database trigger checks it again using
   `date('now', '+5 hours', '+30 minutes')`, so neither depends on the server's time zone. This keeps a forecast that was generated for the current week from
   being contradicted mid-week.

### 5.2 QR generation

* The QR encodes **only an opaque random token** (`secrets.token_urlsafe(24)`), never the
  USN. A screenshot of an old QR stops working after "Regenerate".
* The PNG is rendered server-side with the `qrcode` package (`GET /api/student/qr.png`), so no
  JS QR library is needed on the student side.

### 5.3 Scanning and collection (canteen portal)

1. Staff opens the scanner page; a browser camera QR library (placed in `static/vendor/`)
   decodes the token.
2. JS posts `{token}` to `POST /api/canteen/scan`.
3. Backend: `qr_service.resolve_token` → `meal_window.current_meal()` picks today's meal from
   `MEAL_WINDOWS`, using the current Asia/Kolkata time (staff may override `meal_type`
   explicitly) → insert into `meal_collections`.
4. Response tells staff, at a glance: ok / already collected / invalid QR / outside meal hours,
   plus the student's name, USN and `had_planned` (true only if the student's submitted plan
   says YES for this specific meal).

### 5.4 Daily preparation records

Before service, staff record `servings_prepared`. After service, they optionally add
`servings_leftover`. One upsert endpoint per (date, meal).

### 5.5 Forecast generation

Triggered by staff (`POST /api/forecast/generate`) for a date or a whole week, typically the
day before the week starts, once submissions for that week have closed (submissions for a week
close when it starts). Because plans are locked on submission, regenerating earlier only ever
adds newly submitted "yes" answers. Later this can become a scheduled CLI command; the service is already
request-independent.

---

## 6. Forecasting model (v1)

Breakfast, lunch and dinner are **forecast separately**: every number is computed per meal
type and per weekday, because Monday lunch and Saturday dinner behave very differently.

| Quantity | History window | Matches on |
|---|---|---|
| Show-up rate (§6.2) | previous **8 weeks** (`FORECAST_LOOKBACK_WEEKS`) | same weekday + same meal |
| Baseline (§6.3) | previous **4 weeks** (`BASELINE_LOOKBACK_WEEKS`) | same weekday + same meal |

The two windows are intentionally different: the show-up rate benefits from a longer, steadier
history, while the baseline imitates "cook what we've served recently".

### 6.1 Primary input: weekly plans

```
planned_yes = count of rows in v_submitted_plan_items with will_attend = 1 for (date, meal)
```

### 6.2 Adjustment by historical collection behaviour

Students who plan "yes" don't always show. History is used for exactly one thing: the
show-up rate of planned students, over the last `FORECAST_LOOKBACK_WEEKS` (default 8)
occurrences of the same weekday and meal:

```
historical_show_rate = Σ planned-yes students who collected  /  Σ planned-yes students

predicted_count      = round(planned_yes × historical_show_rate)
```

Only students who submitted a plan and selected "yes" contribute. Collections by students
without a "yes" (no plan, no answer, or planned "no") are **not** added back into the forecast
in any form; they appear only in `actual` and the baseline when meals are compared.

**When there isn't enough history.** History is never invented. If fewer than
`MIN_HISTORY_SAMPLES` (default 3) past meals exist for that weekday and meal, the forecast uses
the configured `DEFAULT_SHOW_RATE` (0.85) and is labelled so nobody mistakes it for a measured
rate. Every forecast row records where its show-up rate came from in `show_rate_source`:

| `show_rate_source` | Meaning | UI |
|---|---|---|
| `historical` | measured from real collections in the 8-week window | normal |
| `default_fallback` | too little history; configured default used | "Estimated (default rate)" badge |
| `demo_history` | measured from a database labelled `demo` | "DEMO DATA" badge |

Demo data: `scripts/seed_demo_data.py` may generate fake history for development, but only in a
separate local database, and it must first set `dataset_info.dataset_kind = 'demo'`. A database
labelled `real` never receives generated history, and every screen shows a DEMO DATA banner
when the label is `demo`.

### 6.3 Baseline for comparison

The baseline is what a canteen would do without NEURALNEXUS: cook roughly what was eaten
recently.

```
baseline_count = mean collected_count for the same weekday and meal
                 over the last BASELINE_LOOKBACK_WEEKS (default 4) weeks
```

### 6.4 Comparison

After a meal is served, `GET /api/forecast/comparison` reports per meal and in aggregate:

* `actual` (collections), `forecast`, `baseline`, `prepared`
* `forecast_error = forecast − actual`, `baseline_error = baseline − actual`
* mean absolute error (MAE) for each method, per meal type
* estimated waste: `prepared − actual` (or recorded leftovers)

This is the evidence for whether plan-driven forecasting beats "same as usual".

### 6.5 Freezing (forecast immutability)

* **Before the meal date:** a forecast can be generated and regenerated any number of times;
  each regeneration overwrites the previous forecast for that meal.
* **From the start of the meal date** (00:00 Asia/Kolkata) onwards, the forecast is immutable:
  it cannot be regenerated, overwritten or deleted, and a forecast can't be created for that
  date for the first time either. Historical forecasts therefore stay exactly as they were
  when the canteen relied on them, and comparison numbers can't be rewritten after the fact.
* Enforced twice: the forecast service skips frozen meals (`skipped_frozen`, or
  `409 forecast_frozen` for a single date), and triggers on `forecasts` in `schema.sql`
  reject any insert, update or delete for a meal date that is today or earlier (IST).

`model_version` lets a later, smarter model (e.g. weighting recent weeks, holiday flags)
coexist with v1 in the same table design.

---

## 7. Conventions shared by all code

* **Time zone: Asia/Kolkata (IST, UTC+05:30)** for every date and time calculation: "today",
  "now", meal windows, the upcoming-week rule, forecast freezing and every stored timestamp.
  Python code uses `zoneinfo.ZoneInfo("Asia/Kolkata")`, never naive `datetime.now()` or UTC;
  SQL uses `date('now', '+5 hours', '+30 minutes')` / `datetime('now', '+5 hours', '+30 minutes')`,
  never `'localtime'` (exact, because IST has no daylight saving).
* Dates `YYYY-MM-DD`, timestamps `YYYY-MM-DD HH:MM:SS`, both in Asia/Kolkata.
* Students are identified by `usn` (University Seat Number) everywhere.
* `meal_type` ∈ `breakfast | lunch | dinner`; weeks start Monday.
* All API responses are JSON. Errors: `{"error": {"code": "snake_case", "message": "Human text"}}`.
* SQL lives in services (or `db.py` helpers), never in blueprints or templates.
* Always use `?` parameters in SQL; never build SQL with f-strings.
* Schema changes go through `database/schema.sql` (and a numbered file in `migrations/` once
  anyone has data they want to keep). See TEAM_GUIDE.md.

---

## 8. Out of scope for v1 (deliberately)

Menus and dish-level forecasting, ingredient quantities, multiple canteens, email
verification/password reset, notifications, and ML models beyond the v1 formula. The schema
leaves room for each (e.g. a `canteen_id` column or a `menu_items` table) without rework.
