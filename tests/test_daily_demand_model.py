import csv
from pathlib import Path

import pytest

from scripts.evaluate_daily_demand import evaluate, read_rows


SAMPLE = Path(__file__).resolve().parents[1] / "data" / "demo" / "ps05_canteen_demand_synthetic.csv"
REQUIRED = ["date", "is_holiday", "menu_type", "special_event", "exam_week",
            "weather_forecast", "actual_demand_meals"]


def test_sample_evaluation_compares_model_to_baseline_and_writes_predictions(tmp_path):
    result = evaluate(read_rows(SAMPLE), tmp_path / "predictions.csv")
    metrics = result["metrics_meals_per_day"]
    assert result["dataset"]["rows"] == 365
    assert result["split"]["test_rows"] == 73
    assert metrics["ridge_model_mae"] < metrics["same_weekday_baseline_mae"]
    assert metrics["ridge_model_rmse"] < metrics["same_weekday_baseline_rmse"]

    with (tmp_path / "predictions.csv").open(newline="", encoding="utf-8") as handle:
        predictions = list(csv.DictReader(handle))
    assert len(predictions) == 73
    assert predictions[0]["date"] == "2025-10-20"
    assert predictions[0]["recommended_preparation_meals"] == predictions[0]["model_prediction"]


def test_read_rows_rejects_missing_columns(tmp_path):
    path = tmp_path / "missing.csv"
    path.write_text("date,actual_demand_meals\n2025-01-01,100\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        read_rows(path)


def test_read_rows_rejects_duplicate_dates(tmp_path):
    path = tmp_path / "duplicates.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=REQUIRED)
        writer.writeheader()
        row = dict(date="2025-01-01", is_holiday="0", menu_type="rice", special_event="0",
                   exam_week="0", weather_forecast="clear", actual_demand_meals="100")
        writer.writerow(row); writer.writerow(row)
    with pytest.raises(ValueError, match="duplicate dates"):
        read_rows(path)


def test_read_rows_rejects_gaps_in_daily_dates(tmp_path):
    path = tmp_path / "gaps.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=REQUIRED)
        writer.writeheader()
        for day in ("2025-01-01", "2025-01-03"):
            writer.writerow(dict(date=day, is_holiday="0", menu_type="rice", special_event="0",
                                 exam_week="0", weather_forecast="clear", actual_demand_meals="100"))
    with pytest.raises(ValueError, match="consecutive daily dates"):
        read_rows(path)


def test_evaluate_requires_a_sufficient_history():
    with pytest.raises(ValueError, match="at least 40 daily rows"):
        evaluate(read_rows(SAMPLE)[:39])
