# NEURALNEXUS: API Reference (v1 contract)

This is the contract between the frontend pages and the Flask backend. Change it here first,
in a PR, before changing code (see TEAM_GUIDE.md).

## Conventions

* Base path `/api`. JSON in, JSON out (except `qr.png`).
* Auth: Flask session cookie set by `/api/auth/login`. JS calls use `credentials: "same-origin"`.
* **Auth column**: `public`, `student`, or `staff` (staff includes managers). `manager` = manager only.
* **Time zone: Asia/Kolkata (IST, UTC+05:30)** for every date, time and timestamp in this API,
  including what "today" and "now" mean. The API never uses UTC or the server's own clock zone.
* Dates `YYYY-MM-DD`; timestamps `YYYY-MM-DD HH:MM:SS` (Asia/Kolkata);
  `meal_type` ∈ `breakfast | lunch | dinner`. Weeks run Monday to Sunday.
  When submitting a plan, `week_start` must be a Monday later than today in Asia/Kolkata.
* Students are identified by their **USN** (University Seat Number), field name `usn`.
* Errors always look like:
  ```json
  { "error": { "code": "plan_already_submitted", "message": "You have already submitted a plan for this week." } }
  ```
  Common codes: `validation_error` (400), `unauthorized` (401), `forbidden` (403),
  `not_found` (404), `conflict` / specific codes (409), rule violations such as
  `week_already_started` (422).

---

## 1. Auth: `/api/auth` (Dev A)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/auth/student/register` | public | Create a student account (also issues the first QR token) |
| POST | `/api/auth/login` | public | Log in a student or staff user |
| POST | `/api/auth/logout` | any | Clear the session |
| GET | `/api/auth/me` | any logged-in | Who am I? Used by every page on load |

**POST /student/register**
```json
// request
{ "usn": "1AB21CS042", "full_name": "Asha Rao", "email": "asha@college.edu",
  "password": "********", "department": "CSE", "hostel": "H2" }
// 201
{ "id": 17, "usn": "1AB21CS042", "full_name": "Asha Rao" }
```
Errors: `400 validation_error`, `409 usn_taken`, `409 email_taken`.

**POST /login**
```json
// request
{ "role": "student", "identifier": "1AB21CS042", "password": "********" }
// or { "role": "staff", "identifier": "kitchen1", "password": "..." }
// identifier = the student's USN for role "student", the staff username for role "staff"
// 200
{ "id": 17, "role": "student", "name": "Asha Rao" }
```
Errors: `401 invalid_credentials`, `403 account_inactive`.

**GET /me** → `200 { "id", "role", "name" }` or `401 unauthorized`.

---

## 2. Student portal: `/api/student` (Dev A). Auth: `student`

| Method | Path | Purpose |
|---|---|---|
| GET | `/profile` | Own profile |
| PATCH | `/profile` | Update name, department, hostel, password |
| GET | `/meal-plans/<week_start>` | Own plan for a week (empty if none) |
| POST | `/meal-plans/<week_start>` | Submit own plan for a week (once; locked immediately) |
| GET | `/qr` | Active token metadata |
| GET | `/qr.png` | Active QR as PNG image |
| POST | `/qr/regenerate` | Revoke current token, issue a new one |
| GET | `/collections?from=&to=` | Own collection history |

**GET /meal-plans/2026-12-07**
```json
{ "week_start": "2026-12-07", "submitted": true, "can_submit": false,
  "submitted_at": "2026-12-04 18:10:00",
  "items": [
    { "meal_date": "2026-12-07", "meal_type": "breakfast", "will_attend": true },
    { "meal_date": "2026-12-07", "meal_type": "lunch",     "will_attend": false }
  ] }
```
No plan yet → same shape with `"submitted": false, "submitted_at": null, "items": []`.
`can_submit` is true only when no plan exists and `week_start` is later than today (Asia/Kolkata).
Only submitted plans are ever returned (a plan mid-submission is not visible).

**POST /meal-plans/2026-12-07**: submits the plan for that week, once. The header and all items
are saved in one database transaction and the plan is locked immediately: there is no endpoint
to edit, resubmit or delete it, and the database rejects such changes too.
```json
{ "items": [ { "meal_date": "2026-12-07", "meal_type": "lunch", "will_attend": true }, ... ] }
```
Rules:
* `week_start` must be a Monday later than today in Asia/Kolkata.
* At least one item; every `meal_date` must fall inside that Monday–Sunday week; at most one item
  per (date, meal). Meals the student leaves out are stored as "no answer".

Responses: `201` with the GET shape. Errors:

| Status | Code | When |
|---|---|---|
| 400 | `validation_error` | bad body, no items, duplicate (date, meal), or a `meal_date` outside the week |
| 400 | `not_a_monday` | `week_start` is not a valid Monday |
| 409 | `plan_already_submitted` | this student already submitted a plan for this week |
| 422 | `week_already_started` | `week_start` is today or earlier (Asia/Kolkata) |

**GET /qr** → `{ "token_id": 5, "issued_at": "...", "image_url": "/api/student/qr.png" }`
(The raw token is only inside the PNG.)

**POST /qr/regenerate** → `201` same shape as GET /qr.

**GET /collections?from=2026-11-01&to=2026-11-30**
```json
{ "collections": [ { "meal_date": "2026-11-03", "meal_type": "lunch",
                     "collected_at": "2026-11-03 12:41:09" } ] }
```

---

## 3. Canteen portal: `/api/canteen` (Dev B). Auth: `staff`

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/scan` | staff | Record a meal collection from a QR token |
| GET | `/collections?date=&meal_type=` | staff | List collections for a meal |
| GET | `/collections/summary?date=` | staff | Live counts per meal vs planned and forecast |
| DELETE | `/collections/<id>` | manager | Void a mistaken scan |
| GET | `/preparations?from=&to=` | staff | List preparation records |
| PUT | `/preparations/<meal_date>/<meal_type>` | staff | Create or update a preparation record |

**POST /scan**
```json
// request (meal_type optional: defaults to the meal whose window contains the current Asia/Kolkata time)
{ "token": "x7Q...", "meal_type": "lunch" }
// 201
{ "status": "collected", "collection_id": 991,
  "student": { "usn": "1AB21CS042", "full_name": "Asha Rao" },
  "meal_date": "2026-12-07", "meal_type": "lunch", "had_planned": true }
```
`had_planned`:
* `true`: the student submitted a plan for this week and chose **YES** for this specific
  `meal_date` and `meal_type`.
* `false`: every other case: no submitted plan for the week, chose NO, or left this meal unanswered.

The scan is recorded either way; `had_planned` is information for staff, not a gate.
Errors, each shown as a clear colour/state on the scanner screen:
`404 invalid_token` (unknown or revoked), `409 already_collected` (includes the earlier
`collected_at`), `422 outside_meal_window`, `403 account_inactive`.

**GET /collections/summary?date=2026-12-07**
```json
{ "date": "2026-12-07",
  "meals": [ { "meal_type": "lunch", "collected": 212, "planned_yes": 240,
               "forecast": 228, "prepared": 235 } ] }
```

**DELETE /collections/991** → `200 { "id": 991, "voided_at": "..." }`. Soft delete only.

**PUT /preparations/2026-12-07/lunch**
```json
// request (servings_leftover usually sent later, after service)
{ "servings_prepared": 235, "servings_leftover": 18, "menu_notes": "Veg biryani" }
// 200
{ "meal_date": "2026-12-07", "meal_type": "lunch", "servings_prepared": 235,
  "servings_leftover": 18, "menu_notes": "Veg biryani", "updated_at": "..." }
```
Errors: `400 validation_error` (negative numbers, bad meal_type).
Editing records older than 2 days requires `manager` (`403 forbidden` otherwise).

---

## 4. Forecasting: `/api/forecast` (Dev C). Auth: `staff`

| Method | Path | Purpose |
|---|---|---|
| GET | `/plan-summary?week_start=` | Yes/no/no-answer counts per date and meal, among submitted plans only |
| POST | `/generate` | Compute forecasts + baselines for a date or week |
| GET | `?date=` or `?week_start=` | Read stored forecasts |
| GET | `/comparison?from=&to=` | Forecast vs baseline vs actual, with error metrics |

**GET /plan-summary?week_start=2026-12-07**
```json
{ "week_start": "2026-12-07", "plans_submitted": 265,
  "days": [ { "meal_date": "2026-12-07",
              "meals": { "breakfast": { "yes": 180, "no": 40, "no_answer": 45 },
                         "lunch":     { "yes": 240, "no": 20, "no_answer": 5 },
                         "dinner":    { "yes": 210, "no": 30, "no_answer": 25 } } } ] }
```
Counting rules:
* Only students who **submitted a plan for this week** are counted. Students without a submitted
  plan are not counted anywhere in this response.
* `plans_submitted` = number of submitted plans for the week.
* `no_answer` = submitted plans that have no choice for that meal.
* For every meal: `yes + no + no_answer = plans_submitted` (e.g. breakfast 180 + 40 + 45 = 265).

**POST /generate**
```json
// request: exactly one of date / week_start
{ "week_start": "2026-12-07" }
// 200
{ "generated": 21, "skipped_frozen": 0 }
```
Forecast immutability:
* A forecast can be generated, and regenerated any number of times, **before its meal date**.
  Regenerating replaces the earlier forecast for that meal.
* **From the meal date onwards it is immutable** (a meal is frozen once today in Asia/Kolkata
  is on or after its `meal_date`). It is never regenerated, overwritten or deleted, so
  historical forecasts stay exactly as they were when the canteen relied on them.
* A `week_start` request regenerates only meals that are not yet frozen and reports the
  rest in `skipped_frozen`.

Errors: `400 validation_error`, `409 forecast_frozen` (a single `date` request for today or an
earlier date).

**GET /forecast?date=2026-12-07**
```json
{ "forecasts": [
  { "meal_date": "2026-12-07", "meal_type": "lunch",
    "predicted_count": 228, "baseline_count": 251.5,
    "planned_yes_count": 240, "show_rate": 0.95, "show_rate_source": "historical",
    "history_samples": 8, "low_confidence": false, "dataset_kind": "real",
    "model_version": "v1", "generated_at": "2026-12-06 20:05:00" } ] }
```

**GET /comparison?from=2026-11-01&to=2026-11-30**
```json
{ "meals": [
    { "meal_date": "2026-11-03", "meal_type": "lunch", "actual": 219,
      "forecast": 228, "baseline": 251.5, "prepared": 240, "leftover": 15,
      "forecast_error": 9, "baseline_error": 32.5 } ],
  "summary": {
    "lunch":     { "forecast_mae": 11.2, "baseline_mae": 27.9, "meals": 30,
                   "estimated_waste_servings": 412 },
    "breakfast": { "...": "..." },
    "dinner":    { "...": "..." } } }
```
Meals without a forecast or with no recorded preparation are still listed, with `null` fields.

Forecast rules behind these numbers (details in ARCHITECTURE.md §6): breakfast, lunch and
dinner are forecast separately; `predicted_count = round(planned_yes_count × show_rate)` with
no walk-in term; `show_rate` uses the previous 8 same-weekday same-meal occurrences;
`baseline_count` uses the previous 4. `low_confidence` is true whenever `show_rate_source` is
not `historical`.

---

## 5. Pages (HTML, not JSON)

Served by Flask, each a thin template plus one JS file.

| Path | Template | JS | Owner |
|---|---|---|---|
| `/` , `/register`, `/login` | `student/login.html`, `student/register.html` | `student/register.js` | Dev A |
| `/student` | `student/dashboard.html` | | Dev A |
| `/student/plan` | `student/meal_plan.html` | `student/meal_plan.js` | Dev A |
| `/student/qr` | `student/qr.html` | `student/qr.js` | Dev A |
| `/canteen/login` | `canteen/login.html` | | Dev B |
| `/canteen/scan` | `canteen/scanner.html` | `canteen/scanner.js` | Dev B |
| `/canteen/preparations` | `canteen/preparations.html` | `canteen/preparations.js` | Dev B |
| `/canteen` (dashboard) | `canteen/dashboard.html` | `canteen/dashboard.js` | Dev B UI, Dev C data |
