"""Create an isolated, visibly labeled demo database for the NEURALNEXUS presentation.

This script never writes to the default database or to an existing database file. It creates
realistic sample history for the canteen dashboard, demo student logins and QR codes, a future
week of meal plans, and forecasts for that week. Run it from the repository root.
"""
import argparse
import getpass
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from app.config import BaseConfig  # noqa: E402
from app.db import get_db, init_db  # noqa: E402
from app.services import auth_service, canteen_service, forecast_service, meal_plan_service  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
MEALS = ("breakfast", "lunch", "dinner")
MEAL_TIMES = (time(8, 0), time(13, 0), time(20, 0))
STUDENTS = (
    "Aarav Sharma", "Aditi Rao", "Ananya Nair", "Arjun Patel", "Diya Menon",
    "Ishaan Kumar", "Kavya Reddy", "Meera Iyer", "Neel Shah", "Pooja Das",
    "Rohan Joshi", "Sana Khan", "Sanjay Rao", "Tara Shetty", "Vihaan Gupta",
    "Zoya Fernandes", "Anil Kumar", "Nisha Suresh",
)


def ask_password():
    password = getpass.getpass("Password for local demo staff and student accounts: ")
    confirmation = getpass.getpass("Confirm demo password: ")
    if password != confirmation:
        raise ValueError("The passwords did not match.")
    if len(password) < 8:
        raise ValueError("Use a demo password with at least 8 characters.")
    return password


def seed(database_path: Path, password: str):
    path = database_path.expanduser()
    if not path.is_absolute():
        path = ROOT / path
    path = path.resolve()
    default_path = Path(BaseConfig.DATABASE).expanduser().resolve()
    if path == default_path:
        raise ValueError("Choose a separate filename; the default local database is protected.")
    if path.exists() and path.stat().st_size > 0:
        raise ValueError(f"Refusing to overwrite an existing file: {path}")

    path.parent.mkdir(parents=True, exist_ok=True)
    app = create_app()
    app.config["DATABASE"] = str(path)
    with app.app_context():
        init_db()
        db = get_db()
        # Label first. Every generated row is therefore clearly marked as demo data.
        db.execute("UPDATE dataset_info SET dataset_kind = 'demo' WHERE id = 1")
        db.commit()

        staff_id = canteen_service.create_staff(
            "kitchen1", "Demo Canteen Staff", password, role="manager"
        )
        students = []
        for index, name in enumerate(STUDENTS, start=1):
            usn = f"1BM26CS{index:03d}"
            auth_service.register_student(
                usn=usn,
                full_name=name,
                email=f"student{index:02d}@demo.example",
                password=password,
                department="Computer Science",
                hostel=f"H{(index % 4) + 1}",
            )
            student = db.execute(
                "SELECT id, usn, full_name FROM students WHERE usn = ?", (usn,)
            ).fetchone()
            token = db.execute(
                "SELECT id FROM qr_tokens WHERE student_id = ? AND revoked_at IS NULL",
                (student["id"],),
            ).fetchone()
            students.append({"id": student["id"], "token_id": token["id"]})

        today = meal_plan_service.today_ist()
        # Seed eight weeks of completed service records for the same-weekday baseline.
        for day_offset in range(56, 0, -1):
            meal_date = today - timedelta(days=day_offset)
            for meal_index, meal_type in enumerate(MEALS):
                base = (10, 15, 12)[meal_index]
                collected = min(
                    len(students),
                    max(4, base + ((day_offset + meal_index * 3 + meal_date.weekday()) % 7) - 3),
                )
                prepared = collected + ((day_offset + meal_index) % 6) + 2
                collected_at = datetime.combine(meal_date, MEAL_TIMES[meal_index], tzinfo=IST)
                for student in students[:collected]:
                    db.execute(
                        "INSERT INTO meal_collections "
                        "(student_id, meal_date, meal_type, collected_at, qr_token_id, scanned_by) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (student["id"], meal_date.isoformat(), meal_type,
                         collected_at.strftime("%Y-%m-%d %H:%M:%S"), student["token_id"], staff_id),
                    )
                db.execute(
                    "INSERT INTO meal_preparations "
                    "(meal_date, meal_type, servings_prepared, servings_leftover, menu_notes, recorded_by) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (meal_date.isoformat(), meal_type, prepared, prepared - collected,
                     "Demo menu", staff_id),
                )
        db.commit()

        # Add today's preparation counts so the service dashboard opens with useful totals.
        today_counts = (12, 18, 14)
        for meal_type, prepared in zip(MEALS, today_counts):
            db.execute(
                "INSERT INTO meal_preparations "
                "(meal_date, meal_type, servings_prepared, menu_notes, recorded_by) "
                "VALUES (?, ?, ?, ?, ?)",
                (today.isoformat(), meal_type, prepared, "Demo menu", staff_id),
            )
        db.commit()

        # Plans are accepted for the next full week. They are submitted through the same service
        # and database rules used by the student portal.
        days_until_monday = 7 - today.weekday()
        next_monday = today + timedelta(days=days_until_monday)
        for student_index, student in enumerate(students):
            items = []
            for day_index in range(7):
                meal_date = next_monday + timedelta(days=day_index)
                for meal_index, meal_type in enumerate(MEALS):
                    attends = (student_index + day_index + meal_index) % 4 != 0
                    items.append({
                        "meal_date": meal_date.isoformat(),
                        "meal_type": meal_type,
                        "will_attend": attends,
                    })
            meal_plan_service.submit_plan(student["id"], next_monday.isoformat(), items)

        forecast_service.generate_many(forecast_service.week_dates(next_monday.isoformat()))

    return path, next_monday


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database", default="instance/neuralnexus-demo.db",
        help="new demo database path (default: instance/neuralnexus-demo.db)",
    )
    args = parser.parse_args()
    try:
        password = ask_password()
        path, next_monday = seed(Path(args.database), password)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Created demo database: {path}")
    print("Dataset label: demo")
    print("Staff login: kitchen1")
    print("Student login: use any seeded USN, for example 1BM26CS001")
    print(f"Student meal plans and forecasts are ready for the week of {next_monday}.")
    print("The same password you entered works for the demo staff and student accounts.")
    print("Run the app with NEURALNEXUS_DATABASE set to this path to use the demo data.")


if __name__ == "__main__":
    main()
