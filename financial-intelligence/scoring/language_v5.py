"""Conservative intent hints, kept separate from financial entity extraction."""
import json
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Protocol

from scoring.nlp import Intent, Understanding, analyze, normalize

REFERENCE = Path(__file__).resolve().parents[1] / "fixtures" / "v5_intent_references.json"
CUES: dict[str, Intent] = {
    "tresorerie": "cashflow", "masrouf": "expenses", "depenses": "expenses", "budgetisation": "allocation",
    "versements": "financing", "liquidite": "cashflow", "epargne": "savings", "investissement": "investment",
    "previsions": "forecast", "engagements": "risks", "passeport": "passport", "justificatif": "readiness",
    "مصاريف": "expenses", "سيولة": "cashflow", "ادخار": "savings", "تمويل": "financing",
}


def fuzzy_score(left: str, right: str) -> float:
    try:
        from rapidfuzz.fuzz import ratio
    except ImportError:
        return SequenceMatcher(None, left, right, autojunk=False).ratio()
    return ratio(left, right) / 100


def _one_edit(left: str, right: str) -> bool:
    if len(left) == len(right):
        mismatches = [i for i, (a, b) in enumerate(zip(left, right)) if a != b]
        return len(mismatches) <= 1 or (len(mismatches) == 2 and mismatches[1] == mismatches[0] + 1
             and left[mismatches[0]] == right[mismatches[1]] and left[mismatches[1]] == right[mismatches[0]])
    if abs(len(left) - len(right)) != 1:
        return False
    short, long = sorted((left, right), key=len)
    return any(long[:index] + long[index + 1:] == short for index in range(len(long)))


def adaptive_understanding(text: str) -> tuple[Understanding, str]:
    base = analyze(text)
    if base.intents or base.mode != "question" or len(text.split()) < 2:
        return base, "deterministic"
    candidates = set()
    for token in normalize(text).split():
        token = token.strip(".,?!؟:;،")
        if not token.isalpha() or len(token) < 5:
            continue
        for word, intent in CUES.items():
            if token[0] == word[0] and _one_edit(token, word) and fuzzy_score(token, word) >= .80:
                candidates.add(intent)
    if len(candidates) == 1:
        return base.model_copy(update={"intents": sorted(candidates)}), "fuzzy"
    return base, "clarification" if candidates else "unresolved"


class Encoder(Protocol):
    def embed(self, samples: list[str], *, query: bool) -> list[list[float]]: ...


@dataclass(frozen=True)
class SemanticCandidate:
    intent: Intent
    similarity: float


class ExperimentalRetriever:
    """Development-only cosine comparison. Scores are similarities, not probabilities."""
    def __init__(self, encoder: Encoder, *, threshold: float, margin: float):
        if not (-1 <= threshold <= 1 and 0 <= margin <= 2):
            raise ValueError("invalid similarity settings")
        examples = json.loads(REFERENCE.read_text(encoding="utf-8"))["examples"]
        self.intents = [row["intent"] for row in examples]
        self.references = encoder.embed([row["text"] for row in examples], query=False)
        self.encoder, self.threshold, self.margin = encoder, threshold, margin

    def candidates(self, text: str) -> list[SemanticCandidate]:
        vectors = self.encoder.embed([text], query=True)
        scores = {}
        for intent, reference in zip(self.intents, self.references, strict=True):
            cosine = sum(left * right for left, right in zip(vectors[0], reference, strict=True))
            scores[intent] = max(scores.get(intent, -1), cosine)
        return [SemanticCandidate(intent, score) for intent, score in sorted(scores.items(), key=lambda item: -item[1])[:3]]

    def classify(self, text: str) -> tuple[Intent | None, list[SemanticCandidate]]:
        candidates = self.candidates(text)
        if not candidates or candidates[0].similarity < self.threshold:
            return None, candidates
        if len(candidates) > 1 and candidates[0].similarity - candidates[1].similarity < self.margin:
            return None, candidates
        return candidates[0].intent, candidates
