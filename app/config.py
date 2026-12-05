"""Configuration classes. Values here are the agreed defaults; override via instance/config.py."""
import os

# Project root = the folder that contains app/, database/ and instance/.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class BaseConfig:
    SECRET_KEY = os.environ.get("NEURALNEXUS_SECRET_KEY", "dev-only-change-me")
    # Absolute path, so the app finds the same database file whichever folder you start it from.
    DATABASE = os.environ.get(
        "NEURALNEXUS_DATABASE",
        os.path.join(PROJECT_ROOT, "instance", "neuralnexus.db"),
    )

    # Meal service windows (24h, canteen local time). Used by the scanner to infer meal_type.
    MEAL_WINDOWS = {
        "breakfast": ("07:00", "10:00"),
        "lunch": ("12:00", "15:00"),
        "dinner": ("19:00", "22:00"),
    }
    # Weekly plans lock immediately on submission; there is no editing window.

    # Forecasting knobs
    FORECAST_LOOKBACK_WEEKS = 8    # history used for collection-rate adjustment
    BASELINE_LOOKBACK_WEEKS = 4    # history used for the baseline average
    MIN_HISTORY_SAMPLES = 3        # below this, fall back to the global default rate
    DEFAULT_SHOW_RATE = 0.85       # used when there is no history yet


class DevConfig(BaseConfig):
    DEBUG = True


class TestConfig(BaseConfig):
    TESTING = True
    DATABASE = ":memory:"
