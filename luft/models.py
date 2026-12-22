"""The forecasters. Each returns one column per quantile, or a single guess for the simple ones."""

import lightgbm as lgb
import numpy as np
import pandas as pd

from .config import QUANTILES
from .features import CALENDAR, READINGS, WEATHER

BANDS = [f"q{round(q * 100)}" for q in QUANTILES]
# Chosen on 2025 only, from three candidates. See the README.
SETTINGS = dict(
    n_estimators=300, learning_rate=0.03, num_leaves=63, min_child_samples=200,
    subsample=0.7, subsample_freq=1, colsample_bytree=0.6, random_state=0, verbose=-1,
)


def same_as_yesterday(rows):
    return rows["same_hour_latest"].fillna(rows["latest"]).fillna(rows["mean_7d"])


def typical_week(rows):
    return rows["same_hour_week_mean"].fillna(rows["mean_7d"]).fillna(rows["latest"])


class Trees:
    """Gradient-boosted trees, one model per quantile."""

    def __init__(self, with_weather, **settings):
        self.columns = CALENDAR + READINGS + (WEATHER if with_weather else [])
        self.settings = {**SETTINGS, **settings}

    def fit(self, rows):
        rows = rows[rows["y"].notna()]
        self.models = [
            lgb.LGBMRegressor(objective="quantile", alpha=q, **self.settings).fit(
                rows[self.columns], rows["y"], categorical_feature=["station"])
            for q in QUANTILES
        ]
        return self

    def predict(self, rows):
        guesses = np.column_stack([m.predict(rows[self.columns]) for m in self.models])
        return pd.DataFrame(np.sort(guesses, axis=1), columns=BANDS, index=rows.index)
