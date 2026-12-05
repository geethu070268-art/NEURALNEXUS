"""Map an Asia/Kolkata timestamp to a configured canteen meal window. Owner: Dev B."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

from flask import current_app

IST = ZoneInfo("Asia/Kolkata")


def current_meal(now=None):
    """Return (IST date, meal_type) or None outside all configured service windows.

    Window starts are inclusive and ends exclusive. Naive ``now`` values are interpreted as IST;
    aware values are converted to IST before matching.
    """
    if now is None:
        local_now = datetime.now(IST)
    elif now.tzinfo is None:
        local_now = now.replace(tzinfo=IST)
    else:
        local_now = now.astimezone(IST)

    local_time = local_now.timetz().replace(tzinfo=None)
    for meal_type, (start_text, end_text) in current_app.config["MEAL_WINDOWS"].items():
        start = time.fromisoformat(start_text)
        end = time.fromisoformat(end_text)
        in_window = start <= local_time < end if start <= end else local_time >= start or local_time < end
        if in_window:
            return local_now.date().isoformat(), meal_type
    return None
