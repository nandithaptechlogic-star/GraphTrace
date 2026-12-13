"""Shared pytest fixtures: isolate sliding-window rate-limit buckets between test cases."""

from __future__ import annotations

import pytest

from app.main import app


@pytest.fixture(autouse=True)
def _reset_rate_limiter_between_tests():
    stack = app.middleware_stack
    while stack is not None:
        if hasattr(stack, "_hits") and hasattr(stack, "_lock"):
            with stack._lock:
                stack._hits.clear()
        stack = getattr(stack, "app", None)
    yield
