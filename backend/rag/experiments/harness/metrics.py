"""Per-question scoring and aggregation. Everything here is measured from retrieval output; nothing calls an LLM.

A unit supports an evidence item when it comes from the evidence document and its body (plus the document title, which
every context block shows) contains every quote of the item.
"""
import math
import random
import statistics

from experiments.dataset.schema import Evidence, Question
from experiments.harness.pipeline import BUDGETS, Retrieval, build_context
from experiments.harness.units import Unit


def supports(u: Unit, ev: Evidence) -> bool:
    text = f"{u.doc.title}\n{u.body}"
    return u.doc.doc_id == ev.doc and all(q in text for q in ev.quotes)


def _first_rank(units: list[Unit], ev: Evidence) -> int | None:
    return next((i for i, u in enumerate(units, start=1) if supports(u, ev)), None)


def score_question(q: Question, r: Retrieval) -> dict:
    ev_ranks = [_first_rank(r.ranked, ev) for ev in q.evidence]
    stale_ranks = [_first_rank(r.ranked, ev) for ev in q.stale]
    rec = {
        "qid": q.qid, "category": q.category, "answerable": q.answerable,
        "ranked": [u.uid for u in r.ranked], "evidence_ranks": ev_ranks, "stale_ranks": stale_ranks,
        "top_score": r.top_score, "seconds": r.seconds, "cpu_seconds": r.cpu_seconds,
        "leak": any(not set(u.doc.acl) & set(q.groups) for u in r.ranked),
    }
    for budget in BUDGETS:
        chosen, used = build_context(r.ranked, budget)
        covered = [any(supports(u, ev) for u in chosen) for ev in q.evidence]
        rec[f"ctx{budget}"] = {
            "units": [u.uid for u in chosen], "tokens": used,
            "evidence_covered": sum(covered), "complete": bool(q.evidence) and all(covered),
            "stale_in_context": any(any(supports(u, ev) for u in chosen) for ev in q.stale),
        }
    return rec


def _ndcg10(ranks: list[int | None]) -> float:
    """Gain 1 per evidence item at its first rank; capped at 1 when one unit holds several items."""
    dcg = sum(1 / math.log2(x + 1) for x in ranks if x and x <= 10)
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(len(ranks), 10) + 1))
    return min(1.0, dcg / ideal)


def _stale_first(rec: dict) -> bool:
    """The outdated statement is ranked above the current one (or only the outdated one was found)."""
    stale = [x for x in rec["stale_ranks"] if x]
    if not stale:
        return False
    current = [x for x in rec["evidence_ranks"] if x]
    return not current or min(stale) < min(current)


def _rate(values: list[bool]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def aggregate(records: list[dict]) -> dict:
    ans = [r for r in records if r["answerable"]]
    out: dict = {"n": len(records), "n_answerable": len(ans)}
    for k in (5, 10, 20):
        out[f"recall@{k}"] = _rate([bool(x and x <= k) for r in ans for x in r["evidence_ranks"]])
        out[f"full_recall@{k}"] = _rate([all(x and x <= k for x in r["evidence_ranks"]) for r in ans])
    out["mrr"] = round(statistics.fmean([1 / min(x for x in r["evidence_ranks"] if x) if any(r["evidence_ranks"]) else 0 for r in ans]), 4) if ans else None
    out["ndcg@10"] = round(statistics.fmean([_ndcg10(r["evidence_ranks"]) for r in ans]), 4) if ans else None
    for budget in BUDGETS:
        ctx = [r[f"ctx{budget}"] for r in ans]
        out[f"ctx{budget}_complete"] = _rate([c["complete"] for c in ctx])
        out[f"ctx{budget}_evidence"] = round(sum(c["evidence_covered"] for c in ctx) / max(1, sum(len(r["evidence_ranks"]) for r in ans)), 4)
        out[f"ctx{budget}_tokens_mean"] = round(statistics.fmean(r[f"ctx{budget}"]["tokens"] for r in records), 1)
    with_stale = [r for r in records if r["stale_ranks"]]
    out["stale_first"] = _rate([_stale_first(r) for r in with_stale])
    out["stale_in_ctx2000"] = _rate([r["ctx2000"]["stale_in_context"] for r in with_stale])
    out["leaks"] = sum(r["leak"] for r in records)
    # Retrieval-side failure attribution at the primary budget (generation failures need an LLM and are not measured).
    out["miss_not_retrieved"] = sum(any(x is None for x in r["evidence_ranks"]) for r in ans)
    out["miss_cut_by_budget"] = sum(all(r["evidence_ranks"]) and not r["ctx2000"]["complete"] for r in ans)
    return out


def latency(records: list[dict]) -> dict:
    s = sorted(r["seconds"] for r in records)
    return {"p50_s": round(statistics.median(s), 4), "p95_s": round(s[min(len(s) - 1, math.ceil(0.95 * len(s)) - 1)], 4),
            "cpu_s_mean": round(statistics.fmean(r["cpu_seconds"] for r in records), 4)}


def tune_abstention(dev: list[dict], test: list[dict]) -> dict:
    """Abstain when top_score < tau; tau maximises balanced accuracy on dev, then is applied unchanged to test."""
    def balanced(rs: list[dict], tau: float) -> tuple[float, float, float]:
        ans = [r["top_score"] >= tau for r in rs if r["answerable"]]
        abst = [r["top_score"] < tau for r in rs if not r["answerable"]]
        a, b = sum(ans) / len(ans), sum(abst) / len(abst)
        return (a + b) / 2, a, b
    taus = sorted({r["top_score"] for r in dev}) + [math.inf]
    tau = max(taus, key=lambda t: balanced(dev, t)[0])
    dev_bal, _, _ = balanced(dev, tau)
    bal, answered, abstained = balanced(test, tau)
    return {"tau": tau, "dev_balanced_acc": round(dev_bal, 4), "test_balanced_acc": round(bal, 4),
            "test_answerable_answered": round(answered, 4), "test_unanswerable_abstained": round(abstained, 4)}


def paired_bootstrap(a: list[bool], b: list[bool], n: int = 5000, seed: int = 7) -> tuple[float, float, float]:
    """Mean of b - a with a 95% percentile interval, resampling questions (paired: same questions in both arms)."""
    rng = random.Random(seed)
    diffs = [y - x for x, y in zip(a, b)]
    means = sorted(statistics.fmean(rng.choices(diffs, k=len(diffs))) for _ in range(n))
    return statistics.fmean(diffs), means[int(0.025 * n)], means[int(0.975 * n)]
