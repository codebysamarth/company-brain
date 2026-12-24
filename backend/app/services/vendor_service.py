from typing import List, Dict, Any
from backend.app.schemas.governance import VendorScores, VendorWeights, VendorRankedItem

def validate_weights(weights: VendorWeights) -> bool:
    """Validate that all 4 vendor evaluation weights sum exactly to 100."""
    total = (
        weights.compliance +
        weights.cost_competitiveness +
        weights.technical_capability +
        weights.reliability
    )
    return total == 100

def calculate_weighted_total(scores: VendorScores, weights: VendorWeights) -> float:
    """
    Calculate weighted total score for vendor evaluation across criteria (0-100 scale).
    Formula: sum(score * weight / 100) rounded to 2 decimal places.
    """
    if not validate_weights(weights):
        raise ValueError("Vendor weights must sum to exactly 100.")
    
    total = (
        scores.compliance * (weights.compliance / 100.0) +
        scores.cost_competitiveness * (weights.cost_competitiveness / 100.0) +
        scores.technical_capability * (weights.technical_capability / 100.0) +
        scores.reliability * (weights.reliability / 100.0)
    )
    return round(total, 2)

def rank_vendors(evaluations: List[Any]) -> List[VendorRankedItem]:
    """
    Rank completed vendor evaluations in descending order of weighted total score.
    """
    sorted_evals = sorted(evaluations, key=lambda x: x.weighted_total, reverse=True)
    rankings = []
    for rank_idx, ev in enumerate(sorted_evals, start=1):
        scores = VendorScores(
            compliance=ev.compliance_score,
            cost_competitiveness=ev.cost_score,
            technical_capability=ev.capability_score,
            reliability=ev.reliability_score
        )
        rankings.append(
            VendorRankedItem(
                rank=rank_idx,
                vendor_name=ev.vendor_name,
                evaluation_id=ev.id,
                weighted_total=ev.weighted_total,
                scores=scores,
                recommendation=ev.recommendation
            )
        )
    return rankings
