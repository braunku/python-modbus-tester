"""Shared reads: many browsers asking for the same data cause one read on the coupler.

A request joins a read of the same key that is still running, or takes a result that started
at most `max_age` seconds ago; otherwise it starts a new read. Errors are shared the same way,
so ten browsers polling an unplugged node also cost one timeout, not ten.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Hashable


class _Entry:
    __slots__ = ("started", "done", "value", "error")

    def __init__(self):
        self.started = time.monotonic()
        self.done = threading.Event()
        self.value: Any = None
        self.error: BaseException | None = None


class SharedReads:
    def __init__(self, keep_s: float = 60.0):
        self._lock = threading.Lock()
        self._entries: dict[Hashable, _Entry] = {}
        self.keep_s = keep_s
        self.reads = 0               # reads actually started (for tests / diagnostics)

    def get(self, key: Hashable, fn: Callable[[], Any], max_age: float = 0.0) -> Any:
        now = time.monotonic()
        with self._lock:
            e = self._entries.get(key)
            if e is not None and (not e.done.is_set() or now - e.started <= max_age):
                own = False
            else:
                e, own = _Entry(), True
                self._entries[key] = e
                self.reads += 1
                if len(self._entries) > 256:
                    self._prune(now)
        if own:
            try:
                e.value = fn()
            except BaseException as ex:      # handed to every waiter
                e.error = ex
            finally:
                e.done.set()
        else:
            e.done.wait()
        if e.error is not None:
            raise e.error
        return e.value

    def invalidate(self, match: Callable[[Hashable], bool]):
        """Forget finished results whose key matches (e.g. after writing an output)."""
        with self._lock:
            for k in [k for k, e in self._entries.items() if e.done.is_set() and match(k)]:
                del self._entries[k]

    def _prune(self, now: float):
        for k in [k for k, e in self._entries.items() if e.done.is_set() and now - e.started > self.keep_s]:
            del self._entries[k]
