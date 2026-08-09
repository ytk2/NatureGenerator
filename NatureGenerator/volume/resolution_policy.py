"""Deterministic Preview and Apply resolution selection."""

from dataclasses import dataclass
import math
from typing import Optional, Tuple

from .volume_request import (
    GyroidVolumeRequest,
    PreviewQuality,
    ResolutionPolicy,
    VolumeExecutionContext,
)


PREVIEW_QUALITY_SCALES = {
    PreviewQuality.DRAFT: 0.50,
    PreviewQuality.STANDARD: 0.75,
    PreviewQuality.FINAL: 1.00,
}
MINIMUM_EFFECTIVE_RESOLUTION = 8


@dataclass(frozen=True)
class VolumeResolutionSelection:
    policy: ResolutionPolicy
    samples_per_cell: Optional[int]
    final_resolution: Tuple[int, int, int]
    effective_resolution: Tuple[int, int, int]
    scale: float


def _scale_axis(value: int, scale: float) -> int:
    return max(
        MINIMUM_EFFECTIVE_RESOLUTION,
        int(math.floor(value * scale + 0.5)),
    )


def derive_samples_per_cell_resolution(
    effective_cell_counts, samples_per_cell: int
) -> Tuple[int, int, int]:
    """Convert physical cell counts to full sample-point counts."""

    if (
        isinstance(samples_per_cell, bool)
        or not isinstance(samples_per_cell, int)
        or samples_per_cell < 4
        or samples_per_cell > 64
    ):
        raise ValueError("Samples per Cell must be between 4 and 64")
    if len(effective_cell_counts) != 3:
        raise ValueError("effective cell counts require three axes")
    return tuple(
        max(
            MINIMUM_EFFECTIVE_RESOLUTION,
            int(math.ceil(cells * samples_per_cell)) + 1,
        )
        for cells in effective_cell_counts
    )


def select_volume_resolution(
    request: GyroidVolumeRequest,
) -> VolumeResolutionSelection:
    """Resolve generation resolution without mutating final UI values."""

    if not isinstance(request, GyroidVolumeRequest):
        raise TypeError("request must be a GyroidVolumeRequest")
    final_resolution = (
        request.resolution
        if request.resolution_policy is ResolutionPolicy.EXPLICIT
        else derive_samples_per_cell_resolution(
            request.domain.effective_cell_counts,
            request.samples_per_cell,
        )
    )
    scale = (
        PREVIEW_QUALITY_SCALES[request.preview_quality]
        if request.execution_context is VolumeExecutionContext.PREVIEW
        else 1.0
    )
    effective = tuple(_scale_axis(value, scale) for value in final_resolution)
    return VolumeResolutionSelection(
        request.resolution_policy,
        (
            request.samples_per_cell
            if request.resolution_policy is ResolutionPolicy.SAMPLES_PER_CELL
            else None
        ),
        final_resolution,
        effective,
        scale,
    )
