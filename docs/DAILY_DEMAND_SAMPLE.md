# Synthetic Daily Demand Model

This is a separate experiment using the synthetic daily aggregate in
`data/demo/ps05_canteen_demand_synthetic.csv`. It does not write to or read from
`instance/neuralnexus.db`, and does not treat daily totals as breakfast, lunch, or dinner scans.

Run from the repository root:

```sh
python scripts/evaluate_daily_demand.py data/demo/ps05_canteen_demand_synthetic.csv \
  --predictions-out work/daily_demand_holdout_predictions.csv
```

The script needs only Python's standard library. It sorts the rows by date, trains an L2-regularized
linear regression on the first 80% of dates, then evaluates the last 20% in time order. It compares
the model with a simple baseline: demand from the same weekday one week earlier. For each holdout
date, the model uses the prior observed day's demand, prior same-weekday demand, a trailing seven-day
mean, calendar features, and the known menu, holiday, event, exam, and weather fields.

`actual_demand_meals`, `meals_prepared`, `estimated_leftover_meals`, and
`estimated_shortage_meals` are not predictor inputs. That prevents target leakage. In a real
next-day workflow, the previous day's actual demand is known; the model predicts the upcoming day.

## Sample result

On this file's final 73 days (2025-10-20 through 2025-12-31), the sample evaluation reported:

| Method | MAE (meals) | RMSE (meals) |
|---|---:|---:|
| Same weekday last week | 23.95 | 30.78 |
| Regularized linear model | 19.51 | 24.86 |

This is one chronological holdout on synthetic data; it is not a guarantee of performance on real
canteen data. Preparation recommendation in the predictions output equals the model's predicted
demand; it adds no safety margin, because the dataset does not define a shortage-cost policy.

To show this model inside the canteen dashboard, the team would need a separate API/UI integration
for daily aggregate forecasts. The existing dashboard remains meal-session based and unchanged.
