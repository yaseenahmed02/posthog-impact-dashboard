"""Internal helpers for the Leverage metric.

Split by signal family so the public `leverage.compute()` module stays a thin
orchestrator under the 400-line limit. Importers outside the metric should use
`impact.metrics.leverage` only.
"""
