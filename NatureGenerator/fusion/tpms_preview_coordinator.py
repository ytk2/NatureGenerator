"""Synchronous, event-coalesced TPMS Preview state without Fusion imports."""

from dataclasses import dataclass
from typing import Optional, Tuple

from volume.preview_identity import (
    TPMSPreviewIdentity,
    preview_request_identity,
)
from volume.volume_request import GyroidVolumeRequest


@dataclass(frozen=True)
class PendingPreview:
    request: GyroidVolumeRequest
    identity: TPMSPreviewIdentity
    manual: bool


class TPMSPreviewCoordinator:
    """Coordinate native inputChanged/executePreview events deterministically."""

    def __init__(self, auto_preview: bool = True) -> None:
        self.auto_preview = bool(auto_preview)
        self.current_identity: Optional[TPMSPreviewIdentity] = None
        self.pending: Optional[PendingPreview] = None
        self.active: Optional[PendingPreview] = None
        self.generating = False
        self.outdated = False
        self.status = "Preview ready"
        self.input_change_count = 0
        self.generation_count = 0
        self.identical_skip_count = 0
        self.invalid_skip_count = 0
        self.reentrant_skip_count = 0
        self.failure_count = 0

    def set_auto_preview(self, enabled: bool) -> bool:
        self.auto_preview = bool(enabled)
        if self.auto_preview and self.pending is not None:
            self.status = "Preview requested"
            return True
        if not self.auto_preview and self.outdated:
            self.status = "Preview outdated — press Preview to update"
        return False

    def request(
        self, request: GyroidVolumeRequest, manual: bool = False
    ) -> bool:
        identity = preview_request_identity(request)
        if not manual:
            self.input_change_count += 1
        if identity == self.current_identity:
            self.pending = None
            self.outdated = False
            self.identical_skip_count += 1
            self.status = "Preview unchanged — identical request"
            return False
        if (
            self.pending is not None
            and identity == self.pending.identity
            and not manual
        ):
            self.identical_skip_count += 1
            self.status = "Preview request coalesced"
            return False
        self.pending = PendingPreview(request, identity, bool(manual))
        self.outdated = True
        if manual or self.auto_preview:
            self.status = "Preview requested"
            return True
        self.status = "Preview outdated — press Preview to update"
        return False

    def mark_invalid(self, message: str) -> None:
        self.pending = None
        self.outdated = True
        self.invalid_skip_count += 1
        self.status = "Preview skipped — invalid input: {}".format(message)

    def begin(self) -> Optional[PendingPreview]:
        if self.generating:
            self.reentrant_skip_count += 1
            self.status = "Preview generation already in progress"
            return None
        if self.pending is None:
            return None
        if not self.pending.manual and not self.auto_preview:
            return None
        self.active = self.pending
        self.pending = None
        self.generating = True
        self.generation_count += 1
        self.status = "Preview generating"
        return self.active

    def complete(self, completed: PendingPreview) -> None:
        if completed != self.active:
            raise ValueError("completed Preview is not active")
        self.current_identity = completed.identity
        self.active = None
        self.generating = False
        self.outdated = self.pending is not None
        self.status = (
            "Preview requested"
            if self.outdated and self.auto_preview
            else "Preview updated"
        )

    def fail(self, failed: PendingPreview, error: Exception) -> None:
        if failed != self.active:
            raise ValueError("failed Preview is not active")
        self.active = None
        self.generating = False
        self.outdated = True
        self.failure_count += 1
        self.status = (
            "Preview failed — previous valid Preview retained: {}".format(
                error
            )
        )

    def reset(self) -> None:
        self.current_identity = None
        self.pending = None
        self.active = None
        self.generating = False
        self.outdated = False
        self.status = "Preview ready"

    @property
    def counters(self) -> Tuple[int, int, int]:
        return (
            self.input_change_count,
            self.generation_count,
            self.identical_skip_count,
        )
