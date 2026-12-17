from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any


def _lock_file(handle: Any, *, exclusive: bool, blocking: bool) -> None:
    """Acquire one byte of a portable advisory lock, failing closed."""

    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b"\0")
        handle.flush()
    handle.seek(0)
    if os.name == "nt":  # pragma: no cover - exercised with a mocked msvcrt module.
        import msvcrt

        if blocking:
            mode = msvcrt.LK_LOCK if exclusive else msvcrt.LK_RLCK
        else:
            mode = msvcrt.LK_NBLCK if exclusive else msvcrt.LK_NBRLCK
        msvcrt.locking(handle.fileno(), mode, 1)
        return
    if os.name == "posix":
        import fcntl

        mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        if not blocking:
            mode |= fcntl.LOCK_NB
        fcntl.flock(handle.fileno(), mode)
        return
    raise RuntimeError(f"unsupported platform for lifecycle locking: {os.name}")


def _unlock_file(handle: Any) -> None:
    handle.seek(0)
    if os.name == "nt":  # pragma: no cover - exercised with a mocked msvcrt module.
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    elif os.name == "posix":
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class InstalledIndex:
    def __init__(self, path: Path):
        self.path = path

    def read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": "1.0.0", "components": {}, "holds": {}, "pending_operations": {}}
        with self._lock(exclusive=False):
            return self._read_unlocked()

    def _read_unlocked(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": "1.0.0", "components": {}, "holds": {}, "pending_operations": {}}
        value = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or value.get("schema_version") != "1.0.0" or not isinstance(value.get("components"), dict):
            raise ValueError("installed component index is invalid")
        value.setdefault("holds", {})
        if not isinstance(value["holds"], dict):
            raise ValueError("installed component holds are invalid")
        value.setdefault("pending_operations", {})
        if not isinstance(value["pending_operations"], dict):
            raise ValueError("pending component operations are invalid")
        value.setdefault("failed_operations", {})
        if not isinstance(value["failed_operations"], dict):
            raise ValueError("failed component operations are invalid")
        return value

    def get(self, component_id: str) -> dict[str, Any] | None:
        return self.read()["components"].get(component_id)

    def record(self, component_id: str, record: dict[str, Any]) -> None:
        with self._lock(exclusive=True):
            value = self._read_unlocked()
            value["components"][component_id] = record
            self._atomic_write(value)

    def remove(self, component_id: str) -> None:
        with self._lock(exclusive=True):
            value = self._read_unlocked()
            value["components"].pop(component_id, None)
            self._atomic_write(value)

    def record_hold(self, offer_id: str, hold: dict[str, Any]) -> None:
        with self._lock(exclusive=True):
            value = self._read_unlocked()
            value["holds"][offer_id] = hold
            self._atomic_write(value)

    def get_hold(self, offer_id: str) -> dict[str, Any] | None:
        return self.read()["holds"].get(offer_id)

    def record_pending(self, plan_id: str, operation: dict[str, Any]) -> None:
        with self._lock(exclusive=True):
            value = self._read_unlocked()
            value["pending_operations"][plan_id] = operation
            self._atomic_write(value)

    def clear_pending(self, plan_id: str) -> None:
        with self._lock(exclusive=True):
            value = self._read_unlocked()
            value["pending_operations"].pop(plan_id, None)
            self._atomic_write(value)

    def get_failure(self, component_id: str) -> dict[str, Any] | None:
        return self.read().get("failed_operations", {}).get(component_id)

    def record_failure(self, component_id: str, record: dict[str, Any]) -> None:
        with self._lock(exclusive=True):
            value = self._read_unlocked()
            value.setdefault("failed_operations", {})[component_id] = record
            self._atomic_write(value)

    def clear_failure(self, component_id: str) -> None:
        with self._lock(exclusive=True):
            value = self._read_unlocked()
            value.get("failed_operations", {}).pop(component_id, None)
            self._atomic_write(value)

    @contextmanager
    def operation_lock(self):
        """Serialize a complete target lifecycle without blocking a second caller."""

        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(f".{self.path.name}.operation.lock")
        with lock_path.open("a+b") as lock:
            try:
                _lock_file(lock, exclusive=True, blocking=False)
            except (BlockingIOError, OSError) as exc:
                raise RuntimeError("another expansion lifecycle operation is active") from exc
            try:
                yield
            finally:
                _unlock_file(lock)

    @contextmanager
    def _lock(self, *, exclusive: bool):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(f".{self.path.name}.lock")
        with lock_path.open("a+b") as lock:
            _lock_file(lock, exclusive=exclusive, blocking=True)
            try:
                yield
            finally:
                _unlock_file(lock)

    def _atomic_write(self, value: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(prefix=f".{self.path.name}.", dir=self.path.parent)
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(value, handle, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary.exists():
                temporary.unlink()
