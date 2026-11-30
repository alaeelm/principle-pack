"""Human validation: accept a principle or return it for revision; a draft is validated when all are accepted."""
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from .model import Deck, DraftData, Reading, ReviewEvent, ReviewState, SourceInfo
from .reading.trace import apply_edit


class ReviewError(ValueError):
    """A review action is not allowed in the current state."""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Draft:
    """A pack under preparation: the parsed deck, one enriched reading and one review state per principle."""

    def __init__(self, data: DraftData):
        self.data = data

    @classmethod
    def create(cls, deck: Deck, readings: Dict[str, Reading], source: SourceInfo, name: str) -> "Draft":
        stamp = now_iso()
        data = DraftData(
            id="dr-" + uuid.uuid4().hex[:12], name=name, created_at=stamp, updated_at=stamp, source=source, deck=deck,
            readings=readings, reviews={p.key: ReviewState() for p in deck.principles},
        )
        return cls(data)

    # -- accessors
    @property
    def id(self) -> str:
        return self.data.id

    @property
    def name(self) -> str:
        return self.data.name

    @property
    def deck(self) -> Deck:
        return self.data.deck

    def _principle(self, key: str):
        p = self.deck.principle(key)
        if p is None:
            raise ReviewError(f"There is no principle with key {key}.")
        return p

    def reading(self, key: str) -> Reading:
        self._principle(key)
        return self.data.readings[key]

    def review(self, key: str) -> ReviewState:
        self._principle(key)
        return self.data.reviews[key]

    def status_of(self, key: str) -> str:
        return self.review(key).status

    def history(self, key: str) -> List[ReviewEvent]:
        return list(self.review(key).history)

    @property
    def progress(self) -> Tuple[int, int]:
        statuses = [self.data.reviews[p.key].status for p in self.deck.principles]
        return sum(1 for s in statuses if s == "accepted"), len(statuses)

    @property
    def is_validated(self) -> bool:
        accepted, total = self.progress
        return total > 0 and accepted == total

    def pending_keys(self) -> List[str]:
        return [p.key for p in self.deck.principles if self.data.reviews[p.key].status != "accepted"]

    def next_key(self, after: Optional[str] = None) -> Optional[str]:
        keys = [p.key for p in self.deck.principles]
        start = keys.index(after) + 1 if after in keys else 0
        for k in keys[start:] + keys[:start]:
            if self.data.reviews[k].status != "accepted":
                return k
        return None

    @property
    def reviewers(self) -> List[str]:
        return sorted({e.actor for st in self.data.reviews.values() for e in st.history})

    @property
    def validated_at(self) -> Optional[str]:
        if not self.is_validated:
            return None
        times = [e.at for st in self.data.reviews.values() for e in st.history if e.action == "accept"]
        return max(times) if times else None

    # -- actions
    @staticmethod
    def _who(name: str, role: str = "reviewer") -> str:
        name = (name or "").strip()
        if not name:
            raise ReviewError(f"A {role} name is required.")
        return name

    def _record(self, key: str, action: str, actor: str, note: str = "") -> None:
        st = self.data.reviews[key]
        st.history.append(ReviewEvent(action=action, actor=actor, at=now_iso(), note=note.strip(),
                                      reading_version=self.data.readings[key].version))
        self.data.updated_at = now_iso()

    def accept(self, key: str, reviewer: str, note: str = "") -> None:
        p = self._principle(key)
        reviewer = self._who(reviewer)
        st = self.data.reviews[key]
        if st.status not in ("pending", "revised"):
            if st.status == "returned":
                raise ReviewError(f"Principle {p.printed_id} was returned for revision; revise it before accepting it.")
            raise ReviewError(f"Principle {p.printed_id} is already accepted.")
        st.status = "accepted"
        self._record(key, "accept", reviewer, note)

    def return_for_revision(self, key: str, reviewer: str, note: str) -> None:
        p = self._principle(key)
        reviewer = self._who(reviewer)
        if not (note or "").strip():
            raise ReviewError("A note explaining what to revise is required.")
        st = self.data.reviews[key]
        if st.status == "returned":
            raise ReviewError(f"Principle {p.printed_id} is already returned for revision.")
        st.status = "returned"
        self._record(key, "return", reviewer, note)

    def revise(self, key: str, editor: str, text: str) -> Reading:
        p = self._principle(key)
        editor = self._who(editor, "editor")
        st = self.data.reviews[key]
        if st.status not in ("returned", "revised"):
            raise ReviewError(f"Principle {p.printed_id} can be revised only after a reviewer returns it.")
        new = apply_edit(self.deck, self.data.readings[key], text, editor)
        self.data.readings[key] = new
        st.status = "revised"
        self._record(key, "revise", editor)
        return new
