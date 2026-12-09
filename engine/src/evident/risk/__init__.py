"""Change risk assessment: deterministic rules over evidence (docs/risk-rules.md).

The engine decides; a model may later summarise. No scores, no percentages: a level
(LOW / MEDIUM / HIGH) and the reasons that set it, each with evidence.
"""

from evident.risk.evaluator import Assessment, assess
from evident.risk.reasons import Reason
from evident.risk.rules import RiskInput

__all__ = ["Assessment", "Reason", "RiskInput", "assess"]
