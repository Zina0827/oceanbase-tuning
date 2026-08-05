#!/usr/bin/env python3
import argparse
from src.a2.train_infer import infer_detector


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--threshold-quantile", type=float, default=0.995)
    args = p.parse_args()
    infer_detector(args.input, args.model, args.output, args.threshold_quantile)


if __name__ == "__main__":
    main()
