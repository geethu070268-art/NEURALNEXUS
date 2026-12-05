# NEURALNEXUS

NEURALNEXUS is a Flask and SQLite canteen meal collection and demand forecasting demo. Students
register with a USN, submit a weekly meal plan and show their QR code at collection. Canteen staff
scan the QR, record preparation quantities and review meal forecasts against a recent-history
baseline.

## Quick demo setup

From the repository folder, create the Python environment once:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a separate demo database with labeled sample records. The script asks for a local password
for the demo staff and student accounts; it never writes to or replaces an existing database file:

```sh
python scripts/seed_demo_data.py
```

Start the app using that demo database:

```sh
NEURALNEXUS_DATABASE=instance/neuralnexus-demo.db ./.venv/bin/flask --app run run --debug --port 5001
```

Open [http://127.0.0.1:5001/canteen/login](http://127.0.0.1:5001/canteen/login). Sign in with
username `kitchen1` and the password you entered when seeding the demo. Every page shows a **DEMO
DATA** label while this sample database is selected.

## Try the workflow

1. Sign in to the canteen portal. The dashboard shows today's date, Breakfast, Lunch and Dinner,
   preparation totals and recent meal collections.
2. Use **Forecast and preparation recommendation** to choose a future date, generate its forecast,
   compare it with the same-weekday baseline, and see the suggested preparation quantity. The
   recommendation equals the predicted serving count. The weekly-plan rules allow submissions only
   for a future Monday-starting week, so the seeded forecast begins on the next such Monday.
3. Visit **Record preparation** to update prepared portions and leftovers for a meal.
4. Register a student at [http://127.0.0.1:5001/register](http://127.0.0.1:5001/register), sign in,
   submit a meal plan for the next available week and open **My QR code**. The demo database also
   includes sample students; their USNs start at `1BM26CS001` and use the demo password.
5. Open **Scan a meal** from the canteen dashboard. The scanner records the student, meal and
   timestamp and blocks a second collection for the same meal session. Camera scanning depends on
   browser QR support; manual token entry is available as a fallback.

Meal collection is available during the configured Asia/Kolkata meal windows: breakfast 07:00–10:00,
lunch 12:00–15:00 and dinner 19:00–22:00.

## Use a fresh non-demo database

The default database is `instance/neuralnexus.db`. Initialize it and create a staff login once:

```sh
./.venv/bin/flask --app run init-db
./.venv/bin/flask --app run create-staff kitchen1 --name "Canteen Staff"
./.venv/bin/flask --app run run --debug
```

The staff password is entered privately in the terminal. Open
[http://127.0.0.1:5000/canteen/login](http://127.0.0.1:5000/canteen/login). For a different
database file, set `NEURALNEXUS_DATABASE` before each Flask command. Demo data is only seeded into
a new, separate database file.

## Run the automated checks

```sh
./.venv/bin/python -m pytest -q
```

See [docs/API.md](docs/API.md) for the API contract and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
for the database and forecasting design.
