#!/usr/bin/env python3
import argparse
from pathlib import Path
import pandas as pd
from src.a1.preprocess import OceanBaseTimeSeriesPreprocessor


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--freq", default="60s")
    args = p.parse_args()

    raw = pd.read_csv(args.input)
    prep = OceanBaseTimeSeriesPreprocessor(freq=args.freq)
    out = prep.fit_transform(raw)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.output, index=False)
    print(f"Wrote {args.output}, shape={out.shape}")


if __name__ == "__main__":
    main()
