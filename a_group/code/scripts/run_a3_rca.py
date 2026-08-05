#!/usr/bin/env python3
import argparse
from pathlib import Path
import pandas as pd
from src.a3.root_cause import MetricRootCauseRanker


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--feature", required=True)
    p.add_argument("--score", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--top-k", type=int, default=10)
    args = p.parse_args()

    out = MetricRootCauseRanker(args.top_k).rank(pd.read_csv(args.feature), pd.read_csv(args.score))
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.output, index=False)
    print(f"Wrote {args.output}, rows={len(out)}")


if __name__ == "__main__":
    main()
