"""Annotation service: the toxicity of the texts of a round is scored by a pool of workers and written in arrival order.

Why a pool: the Detoxify model is heavy to load (seconds, hundreds of MB) and slow to run, so it is loaded once per
process (``textual_data._get_detoxify_scorer``) and the scoring runs on worker threads while the server goes on with
the actions of the batch. Why ordered writes: ``post_toxicity`` rows are written by the thread that calls ``drain`` (or
by ``submit`` when the queue is full), in the order the texts were submitted, so the content of the database does not
depend on which worker finished first and a fixed-seed run still gives the same database.

The queue is bounded (``queue_size`` texts in flight): a full queue makes ``submit`` write the oldest results first
(back-pressure, no unbounded memory). The server calls ``drain`` before a batch of actions is acknowledged and before the
client is counted at the round barrier, so the barrier waits for the annotations of the round.

Sentiment is not here: it is computed in the request (the comment of the same round and ``/get_sentiment`` read it).
With ``workers`` = 0 everything is synchronous (the behavior of the reference).
"""

import threading
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable, Deque, Dict, Optional, Tuple

from YForum.YServer.annotation import textual_data


class AnnotationService:
    def __init__(
        self,
        enabled: bool,
        write: Callable[[Dict[str, Any]], Any],
        workers: int = 2,
        queue_size: int = 64,
        api_key: Optional[str] = None,
        scorer: Optional[Callable[[str, Optional[str]], Optional[Dict[str, float]]]] = None,
    ):
        self.enabled = bool(enabled)
        self._write = write
        self.api_key = api_key
        self.workers = max(int(workers), 0)
        self.queue_size = max(int(queue_size), 1)
        self._scorer = scorer or textual_data.toxicity_scores
        self._lock = threading.RLock()
        self._pending: Deque[Tuple[str, Future]] = deque()
        self._executor = (
            ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="annotate")
            if self.enabled and self.workers
            else None
        )
        self.submitted = 0
        self.written = 0
        self.skipped = (
            0  # texts the model could not score (the reference leaves them without a row)
        )

    # ------------------------------------------------------------------ submit / drain

    def submit_toxicity(self, post_id: str, text: str) -> None:
        if not self.enabled:
            return
        with self._lock:
            self.submitted += 1
            if self._executor is None:
                self._store(post_id, self._scorer(text, self.api_key))
                return
            while len(self._pending) >= self.queue_size:
                self._write_oldest()
            self._pending.append((post_id, self._executor.submit(self._scorer, text, self.api_key)))

    def drain(self) -> int:
        """Wait for every submitted text and write its row; the number of rows written by this call."""
        before = self.written
        with self._lock:
            while self._pending:
                self._write_oldest()
        return self.written - before

    def pending(self) -> int:
        with self._lock:
            return len(self._pending)

    def close(self) -> None:
        self.drain()
        if self._executor is not None:
            self._executor.shutdown(wait=True)
            self._executor = None

    def warmup(self) -> bool:
        """Load the model now (once per process); False when it is not available (texts will have no row)."""
        if not self.enabled or self.api_key:
            return False
        try:
            textual_data._get_detoxify_scorer()
            return True
        except Exception as exc:  # noqa: BLE001
            print(exc)
            return False

    # ------------------------------------------------------------------ internals

    def _write_oldest(self) -> None:
        post_id, future = self._pending.popleft()
        try:
            values = future.result()
        except Exception as exc:  # noqa: BLE001
            print(exc)
            values = None
        self._store(post_id, values)

    def _store(self, post_id: str, values: Optional[Dict[str, float]]) -> None:
        if values is None:
            self.skipped += 1
            return
        self._write({"post_id": post_id, **values})
        self.written += 1
