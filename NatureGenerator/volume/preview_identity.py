"""Deterministic effective geometry identity for TPMS Preview requests."""

from dataclasses import dataclass
from typing import Optional, Tuple

from .resolution_policy import select_volume_resolution
from .volume_request import (
    BoundaryMode,
    GeometryMode,
    GyroidVolumeRequest,
    TPMSType,
    VolumeExecutionContext,
)


@dataclass(frozen=True)
class TPMSPreviewIdentity:
    tpms_type: TPMSType
    geometry_mode: GeometryMode
    wall_thickness: Optional[float]
    resolved_dimensions: Tuple[float, float, float]
    period: float
    iso_value: float
    effective_resolution: Tuple[int, int, int]
    phases: Tuple[float, float, float]
    boundary_mode: BoundaryMode


def preview_request_identity(
    request: GyroidVolumeRequest,
) -> TPMSPreviewIdentity:
    """Return identity for values that affect effective Preview geometry.

    Sizing mode and inactive parameter-bank values are intentionally absent.
    Equivalent Dimensions and Cell Count requests therefore coalesce when
    their resolved physical domains and remaining geometry inputs match.
    """

    if not isinstance(request, GyroidVolumeRequest):
        raise TypeError("request must be a GyroidVolumeRequest")
    if request.execution_context is not VolumeExecutionContext.PREVIEW:
        raise ValueError("Preview identity requires a Preview request")
    return TPMSPreviewIdentity(
        tpms_type=request.tpms_type,
        geometry_mode=request.geometry_mode,
        wall_thickness=(
            request.wall_thickness
            if request.geometry_mode is GeometryMode.THICKENED
            else None
        ),
        resolved_dimensions=request.resolved_dimensions,
        period=request.period,
        iso_value=request.iso_value,
        effective_resolution=select_volume_resolution(
            request
        ).effective_resolution,
        phases=(request.phase_x, request.phase_y, request.phase_z),
        boundary_mode=request.boundary_mode,
    )
