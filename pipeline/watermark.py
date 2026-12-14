"""R2: event-time processing with a watermark.

Idea
----
Rows come in ARRIVAL order, not time order. We keep every not-yet-final
timestamp in a buffer. The watermark is

        watermark = (largest event timestamp seen so far) - lateness (2 h)

It moves forward only when the *event times* in the data move forward - it has
nothing to do with how many rows we processed.

* A timestamp strictly older than the watermark is FINAL: nothing newer than
  2 h can still arrive for it, so duplicates are resolved and it is released.
* Released timestamps come out in chronological order (cell_id as tie-break).
* A row whose timestamp is already final ("after the watermark" = too late) is
  NOT merged in (that would silently change numbers we already emitted).
  It is counted, logged, and dropped.
* At end of file the stream is over, so everything left is flushed.
"""
from .deduplication import pick_winner


class EventTimeBuffer:
    def __init__(self, lateness_sec):
        self.lateness = lateness_sec
        self.pending = {}            # ts -> {cell_id: Reading}
        self.max_ts = None           # largest event time seen
        self.final_before = None     # every ts < this has been released
        self.duplicates_removed = 0
        self.late_rows = 0           # arrived behind the stream head but still in time
        self.too_late_dropped = 0    # arrived after their interval was finalised

    @property
    def watermark(self):
        return None if self.max_ts is None else self.max_ts - self.lateness

    def add(self, r):
        """Add one reading. Returns 'accepted' | 'replaced' | 'ignored' | 'too_late'."""
        if self.final_before is not None and r.ts < self.final_before:
            self.too_late_dropped += 1
            return "too_late"
        if self.max_ts is not None and r.ts < self.max_ts:
            self.late_rows += 1
        if self.max_ts is None or r.ts > self.max_ts:
            self.max_ts = r.ts
        slot = self.pending.setdefault(r.ts, {})
        old = slot.get(r.cell_id)
        if old is None:
            slot[r.cell_id] = r
            return "accepted"
        self.duplicates_removed += 1
        winner = pick_winner(old, r)
        slot[r.cell_id] = winner
        return "replaced" if winner is r else "ignored"

    def pop_ready(self):
        """Release all finalised readings, chronologically."""
        wm = self.watermark
        if wm is None:
            return []
        return self._release([t for t in self.pending if t < wm], wm)

    def flush(self):
        """End of stream: release everything that is left."""
        out = self._release(list(self.pending), None)
        return out

    def _release(self, timestamps, new_final_before):
        out = []
        for t in sorted(timestamps):
            slot = self.pending.pop(t)
            out.extend(slot[c] for c in sorted(slot))
        if new_final_before is not None:
            self.final_before = max(self.final_before or new_final_before, new_final_before)
        return out
