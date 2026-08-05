import json
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader
from .dataset import SlidingWindowDataset
from .model import TransformerAutoEncoder


def _matrix(df):
    cols = [c for c in df.columns if c != "timestamp"]
    return df[cols].values.astype("float32"), cols


def train_detector(input_csv, model_out, report_out, window_size=16, epochs=10, batch_size=32, lr=1e-3):
    df = pd.read_csv(input_csv)
    values, cols = _matrix(df)
    ds = SlidingWindowDataset(values, window_size)
    dl = DataLoader(ds, batch_size=batch_size, shuffle=True)

    model = TransformerAutoEncoder(input_dim=len(cols))
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    loss_fn = torch.nn.MSELoss()
    history = []

    model.train()
    for epoch in range(epochs):
        losses = []
        for x in dl:
            opt.zero_grad()
            y = model(x)
            loss = loss_fn(y, x)
            loss.backward()
            opt.step()
            losses.append(loss.item())
        avg = float(np.mean(losses)) if losses else 0.0
        history.append(avg)
        print(f"epoch={epoch+1}, loss={avg:.6f}")

    Path(model_out).parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model_state": model.state_dict(), "feature_cols": cols, "window_size": window_size, "input_dim": len(cols)}, model_out)

    report = {
        "model": "TransformerAutoEncoder baseline",
        "input_csv": input_csv,
        "feature_count": len(cols),
        "window_size": window_size,
        "epochs": epochs,
        "final_train_loss": history[-1] if history else None
    }
    Path(report_out).parent.mkdir(parents=True, exist_ok=True)
    Path(report_out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def infer_detector(input_csv, model_path, output_csv, threshold_quantile=0.995):
    df = pd.read_csv(input_csv)
    values, cols = _matrix(df)
    ckpt = torch.load(model_path, map_location="cpu")
    model = TransformerAutoEncoder(input_dim=ckpt["input_dim"])
    model.load_state_dict(ckpt["model_state"])
    model.eval()

    ws = ckpt["window_size"]
    ds = SlidingWindowDataset(values, ws)
    dl = DataLoader(ds, batch_size=64, shuffle=False)

    scores = []
    with torch.no_grad():
        for x in dl:
            y = model(x)
            err = ((y - x) ** 2).mean(dim=(1, 2)).cpu().numpy()
            scores.extend(err.tolist())

    aligned = [np.nan] * (ws - 1) + scores
    out = pd.DataFrame({"timestamp": df["timestamp"], "anomaly_score": aligned})
    valid = out["anomaly_score"].dropna()
    thr = float(valid.quantile(threshold_quantile)) if len(valid) else float("inf")
    out["anomaly_label"] = (out["anomaly_score"] >= thr).astype(int)
    out.loc[out["anomaly_score"].isna(), "anomaly_label"] = 0

    Path(output_csv).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(output_csv, index=False)
    print(f"Wrote {output_csv}, threshold={thr:.6f}")
    return out
