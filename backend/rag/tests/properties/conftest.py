"""Property tests for the 27 correctness properties of the 1a design doc (one docstring per property).

Examples are few (each one builds stores or runs the pipeline) and have no deadline (model loads are slow on CPU).
"""
from hypothesis import HealthCheck, settings

settings.register_profile(
    "rag", max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture]
)
settings.load_profile("rag")
