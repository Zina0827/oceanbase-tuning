#!/usr/bin/env python3
import argparse
from src.a2.train_infer import train_detector


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True)
    p.add_argument("--model-out", required=True)
    p.add_argument("--report-out", required=True)
    p.add_argument("--window-size", type=int, default=16)
    p.add_argument("--epochs", type=int, default=10)
    args = p.parse_args()
    train_detector(args.input, args.model_out, args.report_out, window_size=args.window_size, epochs=args.epochs)


if __name__ == "__main__":
    main()
