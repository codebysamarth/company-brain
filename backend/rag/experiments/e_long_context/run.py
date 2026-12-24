"""Experiment E: 1024-token chunks embedded with a long-context model (Alibaba-NLP/gte-modernbert-base, 8192 tokens).

gte-modernbert-base has no query instruction (its sentence-transformers config declares no prompts), so
EmbeddingService.embed_query adds none. E is dense only, because the MiniLM cross-encoder reads at most 512 tokens;
E_rerank measures what reranking adds despite that truncation.

    .venv/Scripts/python.exe -m experiments.e_long_context.run
"""
from pathlib import Path

from experiments.harness.pipeline import Config
from experiments.harness.run import run_all

_E = dict(embed_model="Alibaba-NLP/gte-modernbert-base", chunk_size=1024, chunk_overlap=100)
CONFIGS = [
    Config("E_gte1024", rerank=False, **_E),
    Config("E_gte1024_rerank", rerank=True, **_E),
]

if __name__ == "__main__":
    run_all(CONFIGS, Path(__file__).parent)
