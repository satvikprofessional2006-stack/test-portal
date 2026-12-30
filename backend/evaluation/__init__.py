"""
Universal Evaluation Engine.
"""

from .dispatcher import evaluate_answer
from .aggregation import aggregate_exam_score

__all__ = ["evaluate_answer", "aggregate_exam_score"]
