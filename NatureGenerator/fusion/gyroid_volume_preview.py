"""Transactional Preview ownership for the independent TPMS Volume command."""

from .procedural_preview import ProceduralPreviewController, _valid


class GyroidVolumePreviewController(ProceduralPreviewController):
    """Retain the last valid Preview until candidate insertion succeeds."""

    def __init__(self) -> None:
        super().__init__()
        self._candidate = None
        self._replacing = False
        self._snapshot_mesh = None
        self._snapshot_name = None
        self.maximum_owned_body_count = 0

    @property
    def candidate(self):
        return self._candidate

    @property
    def owned_body_count(self) -> int:
        return sum(
            body is not None and _valid(body)
            for body in (self._body, self._candidate)
        )

    @property
    def has_snapshot(self) -> bool:
        return self._snapshot_mesh is not None

    def remember_snapshot(self, mesh, name: str) -> None:
        if mesh is None:
            raise ValueError("Preview snapshot mesh is required")
        self._snapshot_mesh = mesh
        self._snapshot_name = str(name)

    def restore_if_missing(self, insert):
        """Reinsert cached geometry after Fusion invalidates its transaction."""

        if self._body is not None and _valid(self._body):
            return self._body
        self._body = None
        if self._snapshot_mesh is None:
            return None
        restored = insert(self._snapshot_mesh, self._snapshot_name)
        if restored is None or not _valid(restored):
            self._delete(restored)
            raise RuntimeError("failed to restore the last valid Preview")
        self._body = restored
        self.maximum_owned_body_count = max(
            self.maximum_owned_body_count, self.owned_body_count
        )
        return restored

    def replace_transactionally(self, create):
        if self._replacing:
            raise RuntimeError("Preview replacement is already in progress")
        self._replacing = True
        candidate = None
        try:
            candidate = create()
            self._candidate = candidate
            self.maximum_owned_body_count = max(
                self.maximum_owned_body_count, self.owned_body_count
            )
            if candidate is None:
                raise RuntimeError("preview insertion returned no MeshBody")
            if not _valid(candidate):
                raise RuntimeError("preview insertion returned an invalid MeshBody")
            previous = self._body
            self._body = candidate
            self._candidate = None
            self._delete(previous)
            return candidate
        except Exception:
            self._candidate = None
            if candidate is not self._body:
                self._delete(candidate)
            raise
        finally:
            self._replacing = False

    @staticmethod
    def _delete(body) -> None:
        if body is not None:
            delete = getattr(body, "deleteMe", None)
            if callable(delete):
                try:
                    delete()
                except Exception:
                    pass

    def cleanup(self) -> None:
        current = self._body
        candidate = self._candidate
        self._body = None
        self._candidate = None
        self._snapshot_mesh = None
        self._snapshot_name = None
        self._delete(candidate)
        if current is not candidate:
            self._delete(current)
