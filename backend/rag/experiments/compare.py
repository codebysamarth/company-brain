"""Compare every result file against the B0 baseline and check the pre-registered gates (docs/EXPERIMENTS.md).

Reads the newest result per experiment from experiments/*/results/*.json and writes experiments/summary.md.

    .venv/Scripts/python.exe -m experiments.compare
"""
from pathlib import Path
import json

from experiments.harness.metrics import paired_bootstrap

ROOT = Path(__file__).parent
BASELINE = "B0_baseline_prod"
ORDER = ["B0_baseline_prod", "A_chunk256", "B_chunk510", "C_child128_parent", "D_full", "D_no_metadata", "D_no_keyword",
         "D_no_rerank", "E_gte1024", "E_gte1024_rerank"]


def _load() -> dict[str, dict]:
    newest = {}
    for path in sorted(ROOT.glob("*/results/*.json")):
        r = json.loads(path.read_text())
        newest[r["experiment"]] = r
    return {name: newest[name] for name in ORDER if name in newest} | {k: v for k, v in newest.items() if k not in ORDER}


def _complete(r: dict, split: str | None = None) -> list[bool]:
    return [q["ctx2000"]["complete"] for q in r["questions"] if q["answerable"] and (split is None or q["split"] == split)]


def _pct(x) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}"


def _table(header: list[str], rows: list[list]) -> str:
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + ["| " + " | ".join(map(str, r)) + " |" for r in rows])


def main() -> None:
    results = _load()
    base = results[BASELINE]
    hashes = {r["dataset"]["hash"] for r in results.values()}
    assert len(hashes) == 1, f"results come from different dataset versions: {hashes}"
    out = [f"# Experiment summary (dataset {base['dataset']['version']}, hash {hashes.pop()}, "
           f"{base['dataset']['documents']} docs, {base['dataset']['questions']} questions)\n"]

    rows = []
    for name, r in results.items():
        c, o, s, lat = r["config"], r["overall"], r["store"], r["latency"]
        rows.append([name, c["chunking"], f"{c['chunk_size']}/{c['chunk_overlap']}" if c["chunking"] != "prod" else "512/50 cl100k",
                     c["embed_model"].split("/")[-1], f"{c['rerank_candidates']}" if c["rerank"] else "none",
                     ("hybrid" if c["hybrid"] else "dense") + (" +meta" if c["header"] else ""),
                     s["units"], s["units_truncated_by_embedder"], _pct(o["recall@5"]), _pct(o["recall@10"]), _pct(o["recall@20"]),
                     f"{o['mrr']:.3f}", f"{o['ndcg@10']:.3f}", _pct(o["ctx2000_complete"]), _pct(o["ctx1000_complete"]),
                     o["ctx2000_tokens_mean"], _pct(o["stale_first"]), o["leaks"], lat["p50_s"], lat["p95_s"], lat["cpu_s_mean"],
                     round(s["qdrant_disk_bytes"] / 1e6, 2), r["ingest"]["docs_per_s"]])
    out += ["## Overall (all 144 questions; recall/MRR/context over the answerable ones)\n", _table(
        ["experiment", "chunking", "size/overlap", "embedder", "rerank cands", "retrieval", "units", "truncated", "R@5", "R@10", "R@20",
         "MRR", "nDCG@10", "ctx2000 complete", "ctx1000 complete", "ctx tokens", "stale-first", "leaks", "p50 s", "p95 s",
         "CPU s/q", "index MB", "ingest docs/s"], rows), ""]

    rows = []
    for name, r in results.items():
        d_mean, d_lo, d_hi = paired_bootstrap(_complete(base, "dev"), _complete(r, "dev"))
        t_mean, t_lo, t_hi = paired_bootstrap(_complete(base, "test"), _complete(r, "test"))
        gates = {
            "dev +5 & CI>0": d_mean >= 0.05 and d_lo > 0,
            "test >= 0": t_mean >= 0,
            "no leaks": r["overall"]["leaks"] == 0,
            "stale <= B0": (r["overall"]["stale_first"] or 0) <= (base["overall"]["stale_first"] or 0),
            "R@10 >= B0-2": r["overall"]["recall@10"] >= base["overall"]["recall@10"] - 0.02,
            "p95 <= 3 s": r["latency"]["p95_s"] <= 3.0,
            "index <= 3x": r["store"]["qdrant_disk_bytes"] <= 3 * base["store"]["qdrant_disk_bytes"],
        }
        failed = [g for g, ok in gates.items() if not ok]
        rows.append([name, _pct(r["dev"]["ctx2000_complete"]), _pct(r["test"]["ctx2000_complete"]),
                     f"{100 * d_mean:+.1f} [{100 * d_lo:+.1f}, {100 * d_hi:+.1f}]", f"{100 * t_mean:+.1f} [{100 * t_lo:+.1f}, {100 * t_hi:+.1f}]",
                     "baseline" if name == BASELINE else ("PASS" if not failed else "fail: " + ", ".join(failed))])
    out += ["## Primary metric vs B0, dev and held-out test (paired bootstrap 95% CI, points)\n", _table(
        ["experiment", "dev ctx2000", "test ctx2000", "dev diff vs B0", "test diff vs B0", "gates"], rows), ""]

    cats = sorted({c for r in results.values() for c in r["by_category"]})
    rows = [[name] + [_pct(r["by_category"].get(c, {}).get("ctx2000_complete")) for c in cats if c not in ("unanswerable",)] for name, r in results.items()]
    out += ["## ctx2000 complete by category (answerable questions)\n", _table(["experiment"] + [c for c in cats if c != "unanswerable"], rows), ""]
    rows = [[name] + [_pct(r["by_category"].get(c, {}).get("recall@10")) for c in cats if c != "unanswerable"] for name, r in results.items()]
    out += ["## Recall@10 by category\n", _table(["experiment"] + [c for c in cats if c != "unanswerable"], rows), ""]

    rows = [[name, round(r["abstention"]["tau"], 4), _pct(r["abstention"]["dev_balanced_acc"]), _pct(r["abstention"]["test_balanced_acc"]),
             _pct(r["abstention"]["test_answerable_answered"]), _pct(r["abstention"]["test_unanswerable_abstained"]),
             r["overall"]["miss_not_retrieved"], r["overall"]["miss_cut_by_budget"], _pct(r["overall"]["stale_in_ctx2000"])]
            for name, r in results.items()]
    out += ["## Abstention (threshold on top score, tuned on dev) and failure attribution\n", _table(
        ["experiment", "tau", "dev bal. acc", "test bal. acc", "test answered (answerable)", "test abstained (unanswerable)",
         "not retrieved in top 20", "retrieved but cut by budget", "stale in context"], rows), ""]

    text = "\n".join(out)
    (ROOT / "summary.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
