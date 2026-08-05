import pandas as pd


class MetricRootCauseRanker:
    """A3 baseline：基于指标偏离度和 anomaly_score 相关性的根因排序。"""

    def __init__(self, top_k=10):
        self.top_k = top_k

    def rank(self, feature_df: pd.DataFrame, score_df: pd.DataFrame) -> pd.DataFrame:
        f = feature_df.copy()
        s = score_df.copy()
        f["timestamp"] = pd.to_datetime(f["timestamp"])
        s["timestamp"] = pd.to_datetime(s["timestamp"])
        merged = f.merge(s, on="timestamp", how="inner")

        metric_cols = [c for c in feature_df.columns if c != "timestamp"]
        anomaly_points = merged[merged["anomaly_label"] == 1]
        if anomaly_points.empty:
            return pd.DataFrame(columns=["anomaly_time", "metric_name", "root_cause_score", "rank"])

        mean = merged[metric_cols].mean()
        std = merged[metric_cols].std().replace(0, 1).fillna(1)
        corr = {c: abs(merged[c].corr(merged["anomaly_score"])) if merged[c].std() != 0 else 0 for c in metric_cols}

        rows = []
        for _, row in anomaly_points.iterrows():
            scores = []
            for c in metric_cols:
                deviation = abs((row[c] - mean[c]) / std[c])
                score = float(deviation * (1 + (corr.get(c) or 0)))
                scores.append((c, score))
            scores = sorted(scores, key=lambda x: x[1], reverse=True)[:self.top_k]
            for r, (name, sc) in enumerate(scores, 1):
                rows.append({"anomaly_time": row["timestamp"], "metric_name": name, "root_cause_score": sc, "rank": r})
        return pd.DataFrame(rows)
