"""Experiment B: 512-token chunks, dense + rerank, retrieved chunks only. Also the deployed baseline.

B0 is the worker exactly as deployed (cl100k 512/50, which can overflow bge's window); B enforces the bge tokenizer
(510 tokens + [CLS]/[SEP]), so the pair isolates silent truncation.

    .venv/Scripts/python.exe -m experiments.b_chunk512.run
"""
from pathlib import Path

from experiments.harness.pipeline import Config
from experiments.harness.run import run_all

CONFIGS = [
    Config("B0_baseline_prod", chunking="prod"),
    Config("B_chunk510", chunk_size=510, chunk_overlap=50),
]

if __name__ == "__main__":
    run_all(CONFIGS, Path(__file__).parent)
