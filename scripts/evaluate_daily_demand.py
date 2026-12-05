"""Train a small daily-demand model and compare it with a same-weekday baseline.

This is an isolated experiment for the synthetic aggregate daily dataset. It does not
read or write the application database and does not split daily values into meal sessions.
Only features available before preparation are used; meals_prepared, leftovers, and
shortages are deliberately excluded to prevent target leakage.
"""
import argparse
import csv
import math
from datetime import date
from pathlib import Path


REQUIRED = {
    "date", "is_holiday", "menu_type", "special_event", "exam_week",
    "weather_forecast", "actual_demand_meals",
}


def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED - set(reader.fieldnames or ())
        if missing:
            raise ValueError("CSV is missing columns: " + ", ".join(sorted(missing)))
        rows = list(reader)
    for row in rows:
        row["_date"] = date.fromisoformat(row["date"])
        row["_target"] = int(row["actual_demand_meals"])
        if row["_target"] < 0:
            raise ValueError(f"Demand cannot be negative on {row['date']}.")
    rows.sort(key=lambda row: row["_date"])
    if len({row["date"] for row in rows}) != len(rows):
        raise ValueError("CSV contains duplicate dates.")
    for previous, current in zip(rows, rows[1:]):
        if (current["_date"] - previous["_date"]).days != 1:
            raise ValueError("CSV must contain consecutive daily dates for lag and weekday calculations.")
    return rows


def feature_names(rows):
    menus = sorted({r["menu_type"] for r in rows})
    weather = sorted({r["weather_forecast"] for r in rows})
    names = ["intercept", "holiday", "special_event", "exam_week", "weekday_sin", "weekday_cos",
             "year_day_sin", "year_day_cos", "lag_1", "lag_7", "mean_previous_7"]
    names += [f"menu:{v}" for v in menus]
    names += [f"weather:{v}" for v in weather]
    return names, menus, weather


def make_features(rows, index, menus, weather):
    current = rows[index]
    weekday = current["_date"].weekday()
    year_day = current["_date"].timetuple().tm_yday
    previous = [r["_target"] for r in rows[index - 7:index]]
    return [
        1.0,
        float(int(current["is_holiday"])),
        float(int(current["special_event"])),
        float(int(current["exam_week"])),
        math.sin(2 * math.pi * weekday / 7),
        math.cos(2 * math.pi * weekday / 7),
        math.sin(2 * math.pi * year_day / 365.25),
        math.cos(2 * math.pi * year_day / 365.25),
        float(rows[index - 1]["_target"]),
        float(rows[index - 7]["_target"]),
        sum(previous) / len(previous),
        *[float(current["menu_type"] == value) for value in menus],
        *[float(current["weather_forecast"] == value) for value in weather],
    ]


def solve(matrix, vector):
    """Solve a small dense system with pivoted Gaussian elimination."""
    size = len(vector)
    augmented = [matrix[i][:] + [vector[i]] for i in range(size)]
    for col in range(size):
        pivot = max(range(col, size), key=lambda row: abs(augmented[row][col]))
        if abs(augmented[pivot][col]) < 1e-12:
            continue
        augmented[col], augmented[pivot] = augmented[pivot], augmented[col]
        divisor = augmented[col][col]
        augmented[col] = [value / divisor for value in augmented[col]]
        for row in range(size):
            if row == col:
                continue
            factor = augmented[row][col]
            if factor:
                augmented[row] = [a - factor * b for a, b in zip(augmented[row], augmented[col])]
    return [row[-1] for row in augmented]


def fit_ridge(features, targets, penalty=10.0):
    width = len(features[0])
    means = [sum(row[col] for row in features) / len(features) for col in range(width)]
    scales = [math.sqrt(sum((row[col] - means[col]) ** 2 for row in features) / len(features)) or 1.0
              for col in range(width)]
    scaled = [[1.0 if col == 0 else (row[col] - means[col]) / scales[col]
               for col in range(width)] for row in features]
    matrix = [[sum(row[i] * row[j] for row in scaled) for j in range(width)] for i in range(width)]
    for i in range(1, width):
        matrix[i][i] += penalty
    vector = [sum(row[i] * target for row, target in zip(scaled, targets)) for i in range(width)]
    return solve(matrix, vector), means, scales


def predict(features, model):
    weights, means, scales = model
    return max(0, math.floor(sum(w * (1.0 if i == 0 else (x - means[i]) / scales[i])
                                 for i, (w, x) in enumerate(zip(weights, features))) + 0.5))


def mae(actual, predicted):
    return sum(abs(a - p) for a, p in zip(actual, predicted)) / len(actual)


def rmse(actual, predicted):
    return math.sqrt(sum((a - p) ** 2 for a, p in zip(actual, predicted)) / len(actual))


def evaluate(rows, prediction_path=None):
    if len(rows) < 40:
        raise ValueError("Use at least 40 daily rows for a chronological train/test comparison.")
    first_feature_index = 7
    split = int(len(rows) * 0.8)
    if split <= first_feature_index or split >= len(rows):
        raise ValueError("Could not create a usable chronological train/test split.")
    # Fit category vocabulary on training rows only; unseen holdout categories encode as all-zero.
    names, menus, weather = feature_names(rows[:split])
    train_x = [make_features(rows, i, menus, weather) for i in range(first_feature_index, split)]
    train_y = [rows[i]["_target"] for i in range(first_feature_index, split)]
    model = fit_ridge(train_x, train_y)

    actual, baseline, modeled, output_rows = [], [], [], []
    for i in range(split, len(rows)):
        x = make_features(rows, i, menus, weather)
        y = rows[i]["_target"]
        base = rows[i - 7]["_target"]
        pred = predict(x, model)
        actual.append(y); baseline.append(base); modeled.append(pred)
        output_rows.append({"date": rows[i]["date"], "actual_demand_meals": y,
                            "same_weekday_baseline": base, "model_prediction": pred,
                            "recommended_preparation_meals": pred,
                            "model_absolute_error": abs(y - pred),
                            "baseline_absolute_error": abs(y - base)})

    if prediction_path:
        path = Path(prediction_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=output_rows[0].keys())
            writer.writeheader(); writer.writerows(output_rows)

    return {
        "dataset": {"rows": len(rows), "first_date": rows[0]["date"], "last_date": rows[-1]["date"]},
        "split": {"train_rows": split - first_feature_index, "test_rows": len(rows) - split,
                  "first_test_date": rows[split]["date"], "last_test_date": rows[-1]["date"]},
        "metrics_meals_per_day": {
            "same_weekday_baseline_mae": round(mae(actual, baseline), 2),
            "ridge_model_mae": round(mae(actual, modeled), 2),
            "same_weekday_baseline_rmse": round(rmse(actual, baseline), 2),
            "ridge_model_rmse": round(rmse(actual, modeled), 2),
        },
        "features": names[1:],
        "note": "Daily synthetic data only; one-step predictions use prior observed demand. Not connected to the live meal-level app database.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", help="Path to the daily demand CSV")
    parser.add_argument("--predictions-out", help="Optional path to write chronological holdout predictions as CSV")
    args = parser.parse_args()
    result = evaluate(read_rows(args.csv), args.predictions_out)
    for key, value in result.items():
        if key != "features":
            print(f"{key}: {value}")
    if args.predictions_out:
        print(f"predictions_csv: {args.predictions_out}")


if __name__ == "__main__":
    main()
