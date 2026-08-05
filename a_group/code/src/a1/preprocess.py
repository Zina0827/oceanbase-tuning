import pandas as pd
import numpy as np


class OceanBaseTimeSeriesPreprocessor:
    """A1 数据采集与预处理工具类。"""

    def __init__(self, timestamp_col="timestamp", metric_col="metric_name", value_col="metric_value", freq="60s"):
        self.timestamp_col = timestamp_col
        self.metric_col = metric_col
        self.value_col = value_col
        self.freq = freq
        self.mean_ = None
        self.std_ = None

    def to_wide(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df[self.timestamp_col] = pd.to_datetime(df[self.timestamp_col], errors="coerce")
        df[self.value_col] = pd.to_numeric(df[self.value_col], errors="coerce")
        df = df.dropna(subset=[self.timestamp_col, self.metric_col])
        wide = (
            df.pivot_table(index=self.timestamp_col, columns=self.metric_col, values=self.value_col, aggfunc="mean")
              .sort_index()
              .resample(self.freq)
              .mean()
        )
        wide.columns.name = None
        return wide.reset_index().rename(columns={self.timestamp_col: "timestamp"})

    def fill_missing(self, wide: pd.DataFrame) -> pd.DataFrame:
        df = wide.copy()
        cols = [c for c in df.columns if c != "timestamp"]
        df[cols] = df[cols].ffill().bfill().fillna(0)
        return df

    def winsorize(self, wide: pd.DataFrame, q_low=0.01, q_high=0.99) -> pd.DataFrame:
        df = wide.copy()
        cols = [c for c in df.columns if c != "timestamp"]
        for c in cols:
            low, high = df[c].quantile(q_low), df[c].quantile(q_high)
            if pd.notna(low) and pd.notna(high) and low < high:
                df[c] = df[c].clip(low, high)
        return df

    def fit_normalize(self, wide: pd.DataFrame):
        cols = [c for c in wide.columns if c != "timestamp"]
        self.mean_ = wide[cols].mean()
        self.std_ = wide[cols].std().replace(0, 1).fillna(1)
        return self

    def transform_normalize(self, wide: pd.DataFrame) -> pd.DataFrame:
        if self.mean_ is None or self.std_ is None:
            raise RuntimeError("Call fit_normalize first.")
        df = wide.copy()
        cols = [c for c in df.columns if c != "timestamp"]
        df[cols] = (df[cols] - self.mean_) / self.std_
        return df

    def fit_transform(self, raw_df: pd.DataFrame) -> pd.DataFrame:
        wide = self.to_wide(raw_df)
        wide = self.fill_missing(wide)
        wide = self.winsorize(wide)
        self.fit_normalize(wide)
        return self.transform_normalize(wide)
