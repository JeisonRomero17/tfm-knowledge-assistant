import json
from contextvars import ContextVar
from functools import wraps
from time import perf_counter
from uuid import uuid4


_trace_id = ContextVar("latency_trace_id", default=None)


def measure_stage(stage):
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            token = None

            if _trace_id.get() is None:
                token = _trace_id.set(uuid4().hex[:12])

            started = perf_counter()
            outcome = "returned"

            try:
                return function(*args, **kwargs)
            except BaseException:
                outcome = "raised"
                raise
            finally:
                elapsed_ms = (perf_counter() - started) * 1000

                try:
                    print(
                        "[PERF] " + json.dumps({
                            "trace": _trace_id.get(),
                            "stage": stage,
                            "ms": round(elapsed_ms, 2),
                            "outcome": outcome,
                        }),
                        flush=True,
                    )
                finally:
                    if token is not None:
                        _trace_id.reset(token)

        return wrapped
    return decorate