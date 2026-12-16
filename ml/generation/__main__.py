"""CLI: python -m ml.generation [--seed 42] [--out data/synthetic]"""
from __future__ import annotations

import argparse

from ml.generation.generator import GeneratorConfig, generate, write_dataset
from ml.generation.stats import dataset_stats, format_stats


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate the ClaimShield Nexus synthetic dataset")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="data/synthetic")
    ap.add_argument("--providers", type=int, default=500)
    ap.add_argument("--members", type=int, default=5000)
    ap.add_argument("--referrals", type=int, default=7500, help="normal referrals (injected ones are extra)")
    args = ap.parse_args()
    cfg = GeneratorConfig(seed=args.seed, n_providers=args.providers, n_members=args.members,
                          n_normal_referrals=args.referrals, out_dir=args.out)
    tables = generate(cfg)
    path = write_dataset(tables, args.out, cfg)
    print(format_stats(dataset_stats(tables)))
    print(f"\nWritten to {path.resolve()}")


if __name__ == "__main__":
    main()
