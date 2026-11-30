"""Build the enriched reading of each principle from the material its wording names."""
import math
import re
from collections import Counter
from typing import Dict, List, Sequence, Tuple

from ..deck.figures import interpret_figure
from ..model import AddedSentence, Deck, Node, Principle, Reading, Statement
from ..textutil import content_tokens, stem, words
from .citations import REF_RE, concept_citations, reference_citation, structural_citations

MAX_SECTION_STATEMENTS = 2
SECOND_PICK_RATIO = 0.6
PROSE_KINDS = ("bullet", "paragraph", "lead", "table-row", "kv", "caption")


class _BM25:
    def __init__(self, docs: Sequence[List[str]], k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.n = max(len(docs), 1)
        self.avgdl = (sum(len(d) for d in docs) / self.n) or 1.0
        self.df = Counter(t for d in docs for t in set(d))

    def idf(self, t: str) -> float:
        df = self.df.get(t, 0)
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def score(self, query: Sequence[str], doc: Sequence[str]) -> float:
        tf = Counter(doc)
        dl = len(doc) or 1
        s = 0.0
        for t in set(query):
            f = tf.get(t, 0)
            if f:
                s += self.idf(t) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
        return s


def _prose(node: Node) -> List[Statement]:
    return [s for n in node.iter() for s in n.statements if s.kind in PROSE_KINDS and len(s.text.split()) >= 3]


def _shared_words(statement: str, query_tokens: set) -> List[str]:
    out, seen = [], set()
    for w in words(statement):
        for part in re.split(r"[-']", w):
            st = stem(part)
            if len(part) < 3 or part.isdigit() or st not in query_tokens or st in seen:
                continue
            seen.add(st)
            out.append(part)
    return out[:6]


class ReadingBuilder:
    def __init__(self, deck: Deck):
        self.deck = deck
        corpus = [content_tokens(s.text) for n in deck.iter_nodes() for s in n.statements if s.kind in PROSE_KINDS]
        self.bm25 = _BM25(corpus)

    def build(self, principle: Principle) -> Reading:
        deck = self.deck
        wording = principle.wording
        named = sorted(structural_citations(deck, principle) + concept_citations(deck, principle), key=lambda c: c.start or 0)
        citations = named + [reference_citation(deck, principle)]
        added: List[AddedSentence] = []

        def add(kind: str, text: str, quote, source_key: str, page: int, via, rationale=None):
            added.append(AddedSentence(id=f"s{len(added) + 1}", kind=kind, text=text, quote=quote, source_key=source_key,
                                       source_label=deck.source_label(source_key), page=page, via=via, rationale=rationale))

        if principle.body_kind == "figure" and principle.figure_key and deck.figure(principle.figure_key):
            fig = deck.figure(principle.figure_key)
            if fig.description and not fig.shapes:
                for sentence in fig.description:
                    add("figure", sentence, None, fig.key, fig.page, None,
                        "Interpretation of the figure written by Claude; check it against the image.")
            else:
                for sentence in interpret_figure(fig):
                    add("figure", sentence, None, fig.key, fig.page, None, "Interpretation of the figure, derived from its shapes and labels.")

        query_text = REF_RE.sub(" ", wording)
        query = content_tokens(query_text)
        qset = set(query)
        used = set()
        for c in named:
            if c.status != "resolved" or not c.target_keys:
                continue
            target = c.target_keys[0]
            if c.kind == "concept":
                d = deck.definition(target)
                if d and target not in used:
                    used.add(target)
                    add("material", d.headline, d.headline, d.key, d.page, c.text, "The wording names this defined concept.")
            elif c.kind == "principle":
                p = deck.principle(target)
                if p and target not in used:
                    used.add(target)
                    add("material", p.headline, p.headline, p.key, p.pages[0], c.text, "The wording names this principle.")
            else:
                node = deck.node(target)
                if node is None:
                    continue
                for s, terms in self._rank(node, query, qset):
                    key = (node.key, s.text)
                    if key in used:
                        continue
                    used.add(key)
                    rationale = "Selected from the named part of the deck for the shared terms: " + ", ".join(terms) + "." if terms else None
                    add("material", s.text, s.text, node.key, s.page, c.text, rationale)
        return Reading(principle_key=principle.key, wording=wording, added=added, citations=citations)

    def _rank(self, node: Node, query: List[str], qset: set) -> List[Tuple[Statement, List[str]]]:
        statements = _prose(node)
        if not statements:
            return []
        scored = []
        for i, s in enumerate(statements):
            score = self.bm25.score(query, content_tokens(s.text))
            if score > 0:
                scored.append((score, i, s))
        if not scored:
            return [(statements[0], [])]
        scored.sort(key=lambda t: (-t[0], t[1]))
        picks = [scored[0]]
        for cand in scored[1:MAX_SECTION_STATEMENTS]:
            if cand[0] >= SECOND_PICK_RATIO * scored[0][0]:
                picks.append(cand)
        picks.sort(key=lambda t: t[1])  # deck order
        return [(s, _shared_words(s.text, qset)) for _, _, s in picks]


def build_reading(deck: Deck, principle: Principle) -> Reading:
    return ReadingBuilder(deck).build(principle)


def build_all_readings(deck: Deck) -> Dict[str, Reading]:
    builder = ReadingBuilder(deck)
    return {p.key: builder.build(p) for p in deck.principles}
