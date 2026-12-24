from typing import Literal

def calculate_risk_score(likelihood: int, impact: int) -> int:
    """
    Calculate risk score from likelihood (1-5) and impact (1-5).
    Formula: score = likelihood * impact
    """
    if not (1 <= likelihood <= 5) or not (1 <= impact <= 5):
        raise ValueError("Likelihood and impact must both be between 1 and 5.")
    return likelihood * impact

def get_risk_level(score: int) -> Literal["low", "medium", "high", "critical"]:
    """
    Map a numeric risk score (1-25) to a categorical risk level.
    - 1-4: low
    - 5-9: medium
    - 10-16: high
    - 17-25: critical
    """
    if score <= 4:
        return "low"
    elif score <= 9:
        return "medium"
    elif score <= 16:
        return "high"
    else:
        return "critical"
