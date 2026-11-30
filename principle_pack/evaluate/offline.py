"""Offline rules engine: deterministic retrieval of matching passages and detection of clear conflicts.

It is a screening aid. It finds the passages that discuss each requirement and flags
conflicts it can prove from the text: a different quantity for the same unit, a statement
negated on one side only, or an explicit contrast such as equal weight against counting twice.
"""
import math
import re
from collections import Counter
from statistics import median
from typing import Dict, List, Optional, Sequence, Set, Tuple

from ..model import Document, Evidence, Finding, Pack, PackPrinciple, Passage
from ..textutil import content_tokens, is_negated, quantities, split_sentences
from .common import finding, requirement_units

ENGINE = "offline"
LABEL = "Offline rules engine (heuristic)"
NOTE = ("Verdicts were produced by the offline rules engine. They are heuristic: the engine retrieves the passages "
        "that discuss each requirement and detects clear conflicts (different quantities, opposite statements, "
        "explicit contrasts). Configure an Anthropic credential to evaluate with Claude.")

MATCH = 0.5           # passage coverage needed to count a requirement statement as addressed
CANDIDATE = 0.2       # passage coverage needed before conflicts are looked for
POLARITY = 0.4        # passage coverage needed for an opposite-statement conflict
CONSISTENT_SHARE = 0.6
SCAN = 0.1            # passages below this coverage are not scanned for quantity or contrast conflicts

# Plain-English equivalents (records management vocabulary), applied to stems.
SYNONYMS = {
    "retain": "keep", "retention": "keep", "kept": "keep", "keep": "keep", "store": "keep",
    "delet": "remov", "discard": "remov", "remov": "remov", "destroy": "remov",
    "averag": "mean", "log": "record", "note": "record", "doubl": "twic",
}
CONTRASTS = [({"equal"}, {"twic"}), ({"equal"}, {"more", "favour"}), ({"exclud"}, {"use", "includ"})]
# Generic verbs and fillers that carry no requirement on their own (stems).
WEAK = frozenset({"follow", "written", "writ", "stat", "show", "given", "giv", "mad", "mak", "tak", "taken", "own",
                  "describ", "meant", "local", "detail", "set", "way", "part", "case", "thing"})


CLAIM_RE = re.compile(r"\b(is|are|was|were|be|been|being|has|have|had|does|do|did|can|cannot|may|must|shall|should|"
                      r"will|would|counts?|keeps?|uses?|takes?|stays?|enters?|joins?|remains?)\b", re.IGNORECASE)


def _tokens(text: str, phrases: Sequence[Tuple[re.Pattern, str]] = ()) -> List[str]:
    for pattern, replacement in phrases:
        text = pattern.sub(replacement, text)
    return [SYNONYMS.get(t, t) for t in content_tokens(text) if (len(t) >= 3 or _numeric(t)) and t not in WEAK]


def _concept_phrases(pack: Pack) -> List[Tuple[re.Pattern, str]]:
    """Multi-word defined concepts count as one term plus their head noun ('long-run failure rate' -> concept + 'rate')."""
    out = []
    for i, d in enumerate(sorted(pack.content.definitions, key=lambda d: -len(d.concept))):
        name = d.concept.strip()
        if len(name.split()) < 2:
            continue
        head = re.split(r"\s+of\s+", name.lower())[0].split()[-1]
        marker = "qqconcept" + "".join(chr(97 + int(c)) for c in str(i))
        out.append((re.compile(r"(?<![\w-])" + re.escape(name) + r"s?(?![\w-])", re.IGNORECASE), f"{marker} {head}"))
    return out


class OfflineJudge:
    def __init__(self, pack: Pack, doc: Document):
        self.pack = pack
        self.doc = doc
        self.phrases = _concept_phrases(pack)
        self.passages = [p for p in doc.passages if p.kind not in ("title", "metadata", "heading")]
        self.sentences: Dict[str, List[Tuple[str, List[str]]]] = {
            p.id: [(s, self.tok(s)) for s in split_sentences(p.text)] for p in self.passages}
        self.ptokens = {p.id: set(self.tok(p.text)) for p in self.passages}
        corpus = [t for p in self.passages for _, t in self.sentences[p.id]]
        corpus += [self.tok(u) for pr in pack.content.principles for u in requirement_units(pr)]
        self.n = max(len(corpus), 1)
        self.df = Counter(t for d in corpus for t in set(d))
        self.concepts = [(d.concept.lower(), self.tok(d.headline)) for d in pack.content.definitions if d.concept]

    def tok(self, text: str) -> List[str]:
        return _tokens(text, self.phrases)

    def idf(self, t: str) -> float:
        return math.log((self.n + 1) / (self.df.get(t, 0) + 0.5))

    def _query(self, unit: str) -> Tuple[Dict[str, float], Set[str]]:
        base = {t: self.idf(t) for t in self.tok(unit) if not _numeric(t)}
        expansion: Set[str] = set()
        low = unit.lower()
        for name, toks in self.concepts:
            if re.search(r"(?<![\w-])" + re.escape(name) + r"s?(?![\w-])", low):
                expansion.update(t for t in toks if t not in base)
        return base, expansion

    def _coverage(self, weights: Dict[str, float], expansion: Set[str], tokens: Set[str]) -> float:
        total = sum(weights.values()) or 1.0
        hit = sum(w for t, w in weights.items() if t in tokens)
        hit += 0.5 * sum(self.idf(t) for t in expansion if t in tokens)
        return min(hit / total, 1.0)

    def judge(self, p: PackPrinciple) -> Finding:
        units = requirement_units(p)
        matched: List[Tuple[str, Passage, str, float]] = []
        conflicts: List[Tuple[float, str, Passage, str, str]] = []
        unmatched: List[str] = []
        for unit in units:
            weights, expansion = self._query(unit)
            if not weights:
                continue
            ranked = sorted(((self._coverage(weights, expansion, self.ptokens[q.id]), i, q) for i, q in enumerate(self.passages)),
                            key=lambda t: (-t[0], t[1]))
            top = [(c, q) for c, _, q in ranked[:3] if c >= CANDIDATE]
            distinctive = {t for t, w in weights.items() if w >= median(weights.values())}
            best_sentence = None
            top_ids = {q.id for _, q in top}
            for cov, _, q in ranked:
                if cov < SCAN:
                    break
                for sentence, stoks in self.sentences[q.id]:
                    found = self._conflict(unit, weights, distinctive, cov, sentence, set(stoks), q.id in top_ids)
                    if found:
                        conflicts.append((cov, unit, q, sentence, found))
            if top and top[0][0] >= MATCH:
                cov, q = top[0]
                best_sentence = max(self.sentences[q.id], key=lambda st: self._coverage(weights, expansion, set(st[1])))[0]
                shared = set(weights) & self.ptokens[q.id]
                if len(shared) >= 2 and shared & distinctive:
                    matched.append((unit, q, best_sentence, cov))
                else:
                    unmatched.append(unit)
            else:
                unmatched.append(unit)
        return self._verdict(p, units, matched, conflicts, unmatched)

    def _conflict(self, unit: str, weights: Dict[str, float], distinctive: Set[str], cov: float,
                  sentence: str, stoks: Set[str], in_top: bool) -> Optional[str]:
        shared = set(weights) & stoks
        uq, sq = quantities(unit), quantities(sentence)
        unit_nouns = {u for _, u in uq}
        plain_shared = {t for t in shared if not _numeric(t) and t not in unit_nouns}
        for v1, u1 in uq:
            for v2, u2 in sq:
                if u1 == u2 and u1 != "time" and v1 != v2 and len(plain_shared) >= 2:
                    return f"the principle states {_fmt(v1, u1)} where the document states {_fmt(v2, u2)}"
        for side_a, side_b in CONTRASTS:
            utoks = set(weights)
            for a, b in ((side_a, side_b), (side_b, side_a)):
                if utoks & a and stoks & b and len(shared - a - b) >= 1:
                    wa = sorted(utoks & a)[0]
                    wb = sorted(stoks & b)[0]
                    return f"the principle says “{_word(unit, wa)}” where the document says “{_word(sentence, wb)}”"
        if (in_top and cov >= POLARITY and CLAIM_RE.search(sentence) and is_negated(unit) != is_negated(sentence)
                and len(shared & distinctive) >= 2):
            return "the principle rules this out but the document states it" if is_negated(unit) else "the document negates what the principle requires"
        return None

    def _verdict(self, p: PackPrinciple, units, matched, conflicts, unmatched) -> Finding:
        n = len(units) or 1
        if conflicts:
            conflicts.sort(key=lambda c: -c[0])
            cov, unit, q, sentence, reason = conflicts[0]
            evidence = [Evidence(passage_id=q.id, location=q.location, quote=sentence)]
            for _, _, q2, s2, _ in conflicts[1:]:
                if len(evidence) < 2 and s2 not in [e.quote for e in evidence]:
                    evidence.append(Evidence(passage_id=q2.id, location=q2.location, quote=s2))
            text = (f"The document addresses this principle but conflicts with it: {reason}. "
                    f"Principle statement concerned: “{unit}” The conflicting passage is quoted below.")
            return finding(p, "conflicts", text, evidence, ENGINE)
        if not matched:
            return finding(p, "not_addressed", "No passage of the document bears on the requirement statements of this principle.", [], ENGINE)
        evidence: List[Evidence] = []
        for unit, q, sentence, _ in sorted(matched, key=lambda m: -m[3]):
            if sentence not in [e.quote for e in evidence] and len(evidence) < 3:
                evidence.append(Evidence(passage_id=q.id, location=q.location, quote=sentence))
        share = len(matched) / n
        if share >= CONSISTENT_SHARE:
            text = (f"The document covers {len(matched)} of the {n} requirement statements of this principle and no conflicting "
                    f"statement was detected, for example: “{evidence[0].quote}”")
            return finding(p, "consistent", text, evidence, ENGINE)
        missing = unmatched[0] if unmatched else ""
        text = (f"The document covers {len(matched)} of the {n} requirement statements of this principle, for example: "
                f"“{evidence[0].quote}”. It is silent on: “{missing}”")
        return finding(p, "partial", text, evidence, ENGINE)


def _numeric(token: str) -> bool:
    return token.replace(".", "", 1).isdigit()


def _fmt(value: float, unit: str) -> str:
    v = int(value) if float(value).is_integer() else value
    plural = "" if v == 1 or unit in ("mm",) else "s"
    return f"{v} {unit}{plural}"


def _word(text: str, stem_: str) -> str:
    for w in re.findall(r"[A-Za-z]+", text):
        if w.lower().startswith(stem_[:4]):
            return w
    return stem_


def judge_all(pack: Pack, doc: Document) -> List[Finding]:
    judge = OfflineJudge(pack, doc)
    return [judge.judge(p) for p in pack.content.principles]
