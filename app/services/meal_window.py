"""Map a timestamp to (meal_date, meal_type) using config MEAL_WINDOWS. Owner: Dev B."""


def current_meal(now=None):
    """Return ('YYYY-MM-DD', 'breakfast'|'lunch'|'dinner') or None if outside all windows."""
    raise NotImplementedError
