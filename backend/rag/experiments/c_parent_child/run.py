"""Experiment C: 128-token child chunks are retrieved (dense + rerank); their parent sections go to the LLM.

    .venv/Scripts/python.exe -m experiments.c_parent_child.run
"""
from pathlib import Path

from experiments.harness.pipeline import Config
from experiments.harness.run import run_all

CONFIGS = [Config("C_child128_parent", chunking="parent_child", chunk_size=128, chunk_overlap=16)]

if __name__ == "__main__":
    run_all(CONFIGS, Path(__file__).parent)
