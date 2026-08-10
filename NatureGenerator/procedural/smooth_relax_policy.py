"""Central deterministic work limits for Smooth / Relax."""

from .models import ExecutionContext


SMOOTH_RELAX_PREVIEW_MAX_WORK = 10_000_000
SMOOTH_RELAX_FINAL_MAX_WORK = 25_000_000


class SmoothRelaxWorkLimitError(ValueError):
    """Raised before smoothing allocations when predicted work is excessive."""


def estimate_smooth_relax_work(
    vertex_count: int, face_count: int, iterations: int
) -> int:
    for value, name in (
        (vertex_count, "vertex_count"),
        (face_count, "face_count"),
        (iterations, "iterations"),
    ):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("{} must be an integer".format(name))
    if vertex_count < 0 or face_count < 0:
        raise ValueError("mesh counts must be non-negative")
    if iterations < 1:
        raise ValueError("iterations must be positive")
    return iterations * (vertex_count + face_count) * 2


def smooth_relax_work_limit(context: ExecutionContext) -> int:
    if not isinstance(context, ExecutionContext):
        raise TypeError("context must be an ExecutionContext")
    return (
        SMOOTH_RELAX_PREVIEW_MAX_WORK
        if context is ExecutionContext.PREVIEW
        else SMOOTH_RELAX_FINAL_MAX_WORK
    )


def enforce_smooth_relax_work_limit(
    predicted_work: int,
    vertex_count: int,
    face_count: int,
    iterations: int,
    context: ExecutionContext,
) -> int:
    if isinstance(predicted_work, bool) or not isinstance(predicted_work, int):
        raise TypeError("predicted_work must be an integer")
    if predicted_work < 0:
        raise ValueError("predicted_work must be non-negative")
    limit = smooth_relax_work_limit(context)
    if predicted_work > limit:
        label = "Preview" if context is ExecutionContext.PREVIEW else "Final"
        raise SmoothRelaxWorkLimitError(
            "Smooth / Relax {} rejected: mesh has {:,} vertices and {:,} "
            "faces with {} iterations, predicting {:,} work units above the "
            "active limit of {:,}. Reduce Iterations, simplify the input "
            "mesh, or remove an earlier density-increasing operator.".format(
                label,
                vertex_count,
                face_count,
                iterations,
                predicted_work,
                limit,
            )
        )
    return predicted_work


def validate_smooth_relax_size(
    vertex_count: int,
    face_count: int,
    iterations: int,
    context: ExecutionContext,
) -> int:
    predicted = estimate_smooth_relax_work(
        vertex_count, face_count, iterations
    )
    return enforce_smooth_relax_work_limit(
        predicted, vertex_count, face_count, iterations, context
    )
