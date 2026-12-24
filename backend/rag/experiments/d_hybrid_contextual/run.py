"""Experiment D: C plus a contextual header on each child, hybrid dense + BM25 (RRF), rerank, parent context.

The three ablations each drop one component of D_full.

    .venv/Scripts/python.exe -m experiments.d_hybrid_contextual.run
"""
from pathlib import Path

from experiments.harness.pipeline import Config
from experiments.harness.run import run_all

_D = dict(chunking="parent_child", chunk_size=128, chunk_overlap=16)
CONFIGS = [
    Config("D_full", header=True, hybrid=True, rerank=True, **_D),
    Config("D_no_metadata", header=False, hybrid=True, rerank=True, **_D),
    Config("D_no_keyword", header=True, hybrid=False, rerank=True, **_D),
    Config("D_no_rerank", header=True, hybrid=True, rerank=False, **_D),
]

if __name__ == "__main__":
    run_all(CONFIGS, Path(__file__).parent)
