"""Fusion-independent TPMS command-session input state and event routing."""

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, List, Mapping, MutableMapping, Tuple


DIMENSION_PARAMETER_IDS = ("width", "depth", "height")
CELL_COUNT_PARAMETER_IDS = ("cells_x", "cells_y", "cells_z")


class TPMSInputEventKind(Enum):
    GEOMETRY = "geometry"
    PREVIEW_POLICY = "preview_policy"
    MANUAL_PREVIEW = "manual_preview"
    DISPLAY_ONLY = "display_only"
    DIAGNOSTIC = "diagnostic"
    TRACE_POLICY = "trace_policy"
    OTHER = "other"


def classify_tpms_input_event(
    input_id: str,
    parameter_prefix: str,
    auto_preview_id: str,
    manual_preview_id: str,
    group_prefix: str,
    diagnostic_prefix: str,
    trace_input_id: str = "",
) -> TPMSInputEventKind:
    """Classify one Fusion input ID before broad parameter-prefix checks."""

    if input_id == auto_preview_id:
        return TPMSInputEventKind.PREVIEW_POLICY
    if input_id == manual_preview_id:
        return TPMSInputEventKind.MANUAL_PREVIEW
    if trace_input_id and input_id == trace_input_id:
        return TPMSInputEventKind.TRACE_POLICY
    if input_id.startswith(group_prefix):
        return TPMSInputEventKind.DISPLAY_ONLY
    if input_id.startswith(diagnostic_prefix):
        return TPMSInputEventKind.DIAGNOSTIC
    if input_id.startswith(parameter_prefix):
        return TPMSInputEventKind.GEOMETRY
    return TPMSInputEventKind.OTHER


@dataclass
class TPMSParameterBankState:
    """Raw Fusion control values retained independently for one command."""

    dimensions: Dict[str, float]
    cell_counts: Dict[str, int]
    active_mode: str = "dimensions"
    restoring: bool = False

    def __post_init__(self) -> None:
        self._trace: List[TPMSBankEventTrace] = []
        self._observer = None

    def set_observer(self, observer) -> None:
        """Set an optional diagnostics-only stage observer."""

        self._observer = observer

    def _observe(self, stage: str, controls, **fields) -> None:
        if self._observer is not None:
            self._observer(stage, controls, fields)

    @classmethod
    def from_controls(
        cls,
        controls: Mapping[str, object],
        active_mode: str = "dimensions",
    ) -> "TPMSParameterBankState":
        return cls(
            dimensions={
                parameter_id: float(controls[parameter_id].value)
                for parameter_id in DIMENSION_PARAMETER_IDS
            },
            cell_counts={
                parameter_id: int(controls[parameter_id].value)
                for parameter_id in CELL_COUNT_PARAMETER_IDS
            },
            active_mode=active_mode,
        )

    @classmethod
    def from_definitions(cls, definitions) -> "TPMSParameterBankState":
        """Create authoritative raw-control banks before Fusion inputs."""

        by_id = {item.parameter_id: item for item in definitions}
        return cls(
            dimensions={
                parameter_id: float(by_id[parameter_id].default_value) / 10.0
                for parameter_id in DIMENSION_PARAMETER_IDS
            },
            cell_counts={
                parameter_id: int(by_id[parameter_id].default_value)
                for parameter_id in CELL_COUNT_PARAMETER_IDS
            },
        )

    @staticmethod
    def parameter_mode(parameter_id: str) -> str:
        """Return the owning Domain mode for a semantic parameter ID."""

        if parameter_id in DIMENSION_PARAMETER_IDS:
            return "dimensions"
        if parameter_id in CELL_COUNT_PARAMETER_IDS:
            return "cell_count"
        return ""

    def _snapshot(
        self, mode: str, controls: Mapping[str, object]
    ) -> None:
        if mode == "dimensions":
            for parameter_id in DIMENSION_PARAMETER_IDS:
                self.dimensions[parameter_id] = float(
                    controls[parameter_id].value
                )
        elif mode == "cell_count":
            for parameter_id in CELL_COUNT_PARAMETER_IDS:
                self.cell_counts[parameter_id] = int(
                    controls[parameter_id].value
                )
        else:
            raise ValueError("unsupported Domain Mode bank")

    def handle_edit(
        self,
        parameter_id: str,
        controls: Mapping[str, object],
        edited_value=None,
        event_id: str = "",
        classification: str = "geometry",
    ) -> bool:
        """Capture a user edit only when it belongs to the active bank."""

        before = self.values
        mode_before = self.active_mode
        parameter_mode = self.parameter_mode(parameter_id)
        ignored = self.restoring or (
            bool(parameter_mode) and parameter_mode != self.active_mode
        )
        if parameter_mode and not ignored:
            if parameter_mode == "dimensions":
                self.dimensions[parameter_id] = float(
                    controls[parameter_id].value
                    if edited_value is None
                    else edited_value
                )
            else:
                self.cell_counts[parameter_id] = int(
                    controls[parameter_id].value
                    if edited_value is None
                    else edited_value
                )
        self._append_trace(
            event_id,
            classification,
            mode_before,
            before,
            restored=False,
            ignored=ignored,
        )
        return not ignored

    def sync_active_controls(
        self, controls: Mapping[str, object], stage: str = "boundary"
    ) -> bool:
        """Capture only the currently displayed bank before request reads."""

        if self.restoring:
            return False
        self._observe(
            "active_bank_sync_begin", controls, mode=self.active_mode,
            boundary=stage,
        )
        self._snapshot(self.active_mode, controls)
        self._observe(
            "active_bank_sync_end", controls, mode=self.active_mode,
            boundary=stage,
        )
        return True

    def transition(
        self,
        mode: str,
        controls: MutableMapping[str, object],
        present: Callable[[Mapping[str, object]], None],
        event_id: str = "",
        classification: str = "geometry",
    ) -> bool:
        """Snapshot, switch presentation, and verify the live destination."""

        if self.restoring:
            before = self.values
            self._append_trace(
                event_id,
                classification,
                self.active_mode,
                before,
                restored=False,
                ignored=True,
            )
            return False
        before = self.values
        mode_before = self.active_mode
        self._observe(
            "outgoing_bank_snapshot_begin",
            controls,
            mode=mode_before,
        )
        self._snapshot(mode_before, controls)
        self._observe(
            "outgoing_bank_snapshot_end",
            controls,
            mode=mode_before,
        )
        if mode == "dimensions":
            bank = self.dimensions
        elif mode == "cell_count":
            bank = self.cell_counts
        else:
            raise ValueError("unsupported Domain Mode bank")
        self.active_mode = mode
        self._observe(
            "active_mode_transition",
            controls,
            mode_before=mode_before,
            mode_after=mode,
        )
        self.restoring = True
        try:
            self._observe(
                "destination_bank_presentation_begin",
                controls,
                mode=mode,
            )
            present(bank)
        finally:
            self._observe(
                "destination_bank_presentation_end",
                controls,
                mode=mode,
            )
            self.restoring = False
        self._append_trace(
            event_id,
            classification,
            mode_before,
            before,
            restored=True,
            ignored=False,
        )
        return True

    def _append_trace(
        self,
        event_id: str,
        classification: str,
        mode_before: str,
        banks_before,
        restored: bool,
        ignored: bool,
    ) -> None:
        self._trace.append(
            TPMSBankEventTrace(
                event_id=event_id,
                classification=classification,
                active_mode_before=mode_before,
                active_mode_after=self.active_mode,
                dimensions_before=banks_before[0],
                dimensions_after=self.values[0],
                cell_counts_before=banks_before[1],
                cell_counts_after=self.values[1],
                controls_restored=restored,
                ignored_during_restoration=ignored and self.restoring,
                ignored=ignored,
            )
        )

    @property
    def trace(self) -> Tuple["TPMSBankEventTrace", ...]:
        return tuple(self._trace)

    @property
    def values(
        self,
    ) -> Tuple[Tuple[Tuple[str, float], ...], Tuple[Tuple[str, int], ...]]:
        return (
            tuple(
                (parameter_id, self.dimensions[parameter_id])
                for parameter_id in DIMENSION_PARAMETER_IDS
            ),
            tuple(
                (parameter_id, self.cell_counts[parameter_id])
                for parameter_id in CELL_COUNT_PARAMETER_IDS
            ),
        )


@dataclass(frozen=True)
class TPMSBankEventTrace:
    event_id: str
    classification: str
    active_mode_before: str
    active_mode_after: str
    dimensions_before: Tuple[Tuple[str, float], ...]
    dimensions_after: Tuple[Tuple[str, float], ...]
    cell_counts_before: Tuple[Tuple[str, int], ...]
    cell_counts_after: Tuple[Tuple[str, int], ...]
    controls_restored: bool
    ignored_during_restoration: bool
    ignored: bool
