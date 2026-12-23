"""Network jobs off the game's thread, with a limit on how long anyone is made to wait."""

import threading
import time
from collections.abc import Callable

LIMIT = 60.0  # seconds; after this the job is stopped and the player gets the game back


class Task:
    """job(cancel) runs on its own thread and should give up once cancel is set. A result that
    arrives after that is handed to discard, so nothing is left open behind the player's back."""

    def __init__(self, job: Callable, discard: Callable = lambda value: None, limit: float | None = LIMIT) -> None:
        self.cancel = threading.Event()
        self.done, self.value, self.error = False, None, ""
        self.deadline = None if limit is None else time.monotonic() + limit
        self._lock = threading.Lock()
        self._discard = discard
        threading.Thread(target=self._run, args=(job,), daemon=True).start()

    def _run(self, job: Callable) -> None:
        try:
            value = job(self.cancel)
        except OSError as error:
            self.error = str(error)
        else:
            with self._lock:
                if self.cancel.is_set():
                    self._discard(value)
                else:
                    self.value = value
        self.done = True

    @property
    def overdue(self) -> bool:
        return self.deadline is not None and not self.done and time.monotonic() > self.deadline

    def stop(self) -> None:
        with self._lock:
            self.cancel.set()
            if self.value is not None:  # it had just finished
                self._discard(self.value)
                self.value = None
