"""Experiment A: 256-token chunks (bge tokenizer), dense + rerank, retrieved chunks only.

    .venv/Scripts/python.exe -m experiments.a_chunk256.run
"""
from pathlib import Path

from experiments.harness.pipeline import Config
from experiments.harness.run import run_all

CONFIGS = [Config("A_chunk256", chunk_size=256, chunk_overlap=25)]

if __name__ == "__main__":
    run_all(CONFIGS, Path(__file__).parent)
