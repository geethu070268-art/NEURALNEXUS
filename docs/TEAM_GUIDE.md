# NEURALNEXUS: Team Collaboration Guide (3 developers)

## 1. Ownership

Each developer owns a vertical slice: its blueprint, services, templates, JS, CSS and tests.
"Owner" means you review every change there, not that nobody else may touch it.

| | Dev A: Student slice | Dev B: Canteen slice | Dev C: Data & forecasting |
|---|---|---|---|
| Blueprints | `auth`, `student` | `canteen` | `forecast` |
| Services | `qr_service` (issue, render) | `meal_window`, `qr_service.resolve_token` | `forecast_service`, `baseline_service` |
| Shared code | `auth_utils.py` | `db.py create-staff` command | `db.py`, `errors.py`, `config.py`, `schema.sql`, `static/js/shared/api.js`, `tests/conftest.py` |
| Pages | student register/login/dashboard/plan/QR | canteen login/scanner/preparations/dashboard UI | dashboard data + comparison views |
| Tables written | `students`, `meal_plans`, `meal_plan_items`, `qr_tokens` | `meal_collections`, `meal_preparations`, `staff_users` | `forecasts`, `dataset_info` (demo seeding only) |
| Tables read | (own) | `students`, `qr_tokens`, `v_submitted_plan_items` | everything (read-only outside `forecasts`); plans only via `v_submitted_plan_items` |

**Rule of thumb:** only the owning slice *writes* to a table. Reading across slices is fine,
through a service function, not by copying SQL.

## 2. How everyone interacts with the backend

1. **`docs/API.md` is the contract.** Frontend JS is written against it, not against whatever
   the Python currently does. Need a new field or endpoint? Edit API.md in a small PR first,
   get the owner's approval, then implement.
2. **`database/schema.sql` is the single source of truth.** Nobody creates tables from Python.
   Schema changes: PR touching `schema.sql` (+ a numbered `migrations/NNN_description.sql` once
   anyone has data worth keeping), reviewed by Dev C, announced in chat because everyone must
   re-run `flask --app run init-db`.
3. **All DB access goes through `db.get_db()`** inside services. Blueprints parse input, check
   auth, call a service, and shape JSON. No SQL in blueprints, templates or JS.
4. **All frontend calls go through `static/js/shared/api.js`**, so error handling and the
   session cookie work the same everywhere.
5. **Errors use `errors.api_error(code, message, status)`**, so the UI can switch on `code`.
6. **Config, not constants.** Meal windows and forecast knobs live in `config.py`.

## 3. Local setup (each developer)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
flask --app run init-db                                # creates instance/neuralnexus.db
flask --app run create-staff kitchen1                  # once Dev B implements it
flask --app run run --debug
pytest
```

Each developer has their own `instance/neuralnexus.db`; it is git-ignored. Use
`python scripts/seed_demo_data.py` (Dev C) to create an isolated `instance/neuralnexus-demo.db`
with several weeks of fake history for forecasting. The script sets
`dataset_info.dataset_kind = 'demo'` before writing sample rows, prompts for a local demo password,
and refuses to overwrite any existing database file. Run the app with
`NEURALNEXUS_DATABASE=instance/neuralnexus-demo.db` to use it. Never copy demo rows into a real
database.

## 4. Git workflow

* `main` always runs. Nobody pushes to it directly.
* Branches: `a/meal-plan-api`, `b/scanner-page`, `c/baseline-service` (initial + topic).
* Small PRs (aim for under ~300 lines). One reviewer minimum: the owner of the code touched;
  if you own it, any teammate.
* A PR includes tests for the endpoints it implements and passes `pytest`.
* Commit messages: imperative, e.g. `Add POST /api/student/meal-plans`.
* Rebase on `main` before merging; squash-merge.

## 5. Build order (dependencies between slices)

Week 1 is about unblocking each other, so shared foundations land first.

1. **Dev C**: `db.py`, `errors.py`, `api.js`, `tests/conftest.py`, schema review. *Unblocks everyone.*
2. **Dev A**: register/login/me + `@login_required`. *Unblocks Dev B's and Dev C's protected routes.*
3. In parallel:
   * Dev A: one-time meal plan submission (confirm dialog; header + items + mark `submitted`
     in one transaction; upcoming-week rule) + QR issue/PNG.
   * Dev B: `create-staff`, `meal_window`, `POST /scan`, preparations.
   * Dev C: `seed_demo_data.py` (demo-labelled DB only), `plan-summary`, baseline (4 weeks),
     forecast (planned yes × 8-week show-up rate, labelled fallback when history is short).
4. **Dev B + Dev C**: canteen dashboard (summary + comparison).
5. Everyone: end-to-end walk-through: register → submit plan (now locked) → generate forecast → scan →
   record prep → comparison.

Until auth lands, Dev B and Dev C can test with a temporary fixture that sets
`session["user_id"]` and `session["role"]` in the test client.

## 6. Shared test fixtures

`tests/conftest.py` (Dev C) provides an app using `TestConfig` (in-memory SQLite, fresh schema
per test), a `client`, and helpers such as `make_student()`, `make_staff()`, `login_as(role)`.
Add helpers there rather than duplicating setup in each test file.

## 7. Definition of done for an endpoint

* Matches API.md exactly (paths, fields, error codes).
* Auth decorator applied.
* Input validated; bad input returns `400 validation_error`, never a 500.
* SQL parameterised; DB constraints relied on (e.g. catch `IntegrityError` for
  `already_collected`) rather than check-then-insert.
* Multi-row writes that belong together (e.g. a meal plan submission) run in one transaction.
* Never work around a database trigger. If a trigger blocks something, the API contract is
  what needs discussing, not the trigger. Map trigger messages to API error codes
  (`plan_already_submitted` → 409, `week_already_started` → 422, `not_a_monday` → 400,
  `meal_date_outside_plan_week` / `plan_empty` → 400 `validation_error`).
* Tests for the happy path and each documented error.

## 8. Communication

* A short daily async update: done / next / blocked.
* Anything that changes API.md, schema.sql or config.py is announced to all three.
* Disagreements on the contract are settled by the endpoint's owner, schema by Dev C.
