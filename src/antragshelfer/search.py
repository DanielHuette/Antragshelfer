import math
import re
from collections import Counter
from collections.abc import Callable, Sequence

from antragshelfer.sources import Passage

TOKEN = re.compile(r"[a-zäöüß0-9]+")
STOPWORDS = frozenset(
    {
        "aber",
        "alle",
        "als",
        "also",
        "am",
        "an",
        "auch",
        "auf",
        "aus",
        "bei",
        "bin",
        "bis",
        "bzw",
        "da",
        "damit",
        "dann",
        "das",
        "dass",
        "dem",
        "den",
        "der",
        "des",
        "die",
        "dies",
        "diese",
        "dieser",
        "dieses",
        "doch",
        "du",
        "durch",
        "ein",
        "eine",
        "einem",
        "einen",
        "einer",
        "eines",
        "er",
        "es",
        "für",
        "hat",
        "haben",
        "hatte",
        "ich",
        "ihr",
        "ihre",
        "ihrem",
        "ihren",
        "ihrer",
        "im",
        "in",
        "ist",
        "ja",
        "kann",
        "kein",
        "keine",
        "mich",
        "mir",
        "mit",
        "muss",
        "nach",
        "nicht",
        "noch",
        "nur",
        "ob",
        "oder",
        "sein",
        "sich",
        "sie",
        "sind",
        "so",
        "soll",
        "über",
        "um",
        "und",
        "uns",
        "unter",
        "vom",
        "von",
        "vor",
        "war",
        "was",
        "weil",
        "wenn",
        "wer",
        "wie",
        "wird",
        "wir",
        "wo",
        "zu",
        "zum",
        "zur",
    }
)
SUFFIXES = ("ungen", "ung", "heit", "keit", "en", "er", "es", "e", "n", "s")
MIN_STEM = 4
RANK_FUSION_OFFSET = 60
K1 = 1.5
B = 0.75


def stem(word: str) -> str:
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= MIN_STEM:
            return word[: -len(suffix)]
    return word


def terms(text: str) -> list[str]:
    folded = text.casefold().replace("§", " paragraf ")
    return [stem(word) for word in TOKEN.findall(folded) if word not in STOPWORDS]


class SearchIndex:
    def __init__(self, passages: Sequence[Passage]) -> None:
        self.passages = list(passages)
        self._documents = [Counter(terms(f"{p.title} {p.text}")) for p in self.passages]
        self._lengths = [sum(document.values()) for document in self._documents]
        self._average_length = sum(self._lengths) / len(self._lengths)
        frequencies: Counter[str] = Counter()
        for document in self._documents:
            frequencies.update(document.keys())
        count = len(self._documents)
        self._idf = {
            term: math.log(1 + (count - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in frequencies.items()
        }

    def search(
        self, query: str, limit: int, accept: Callable[[Passage], bool] | None = None
    ) -> list[Passage]:
        query_terms = set(terms(query))
        scored: list[tuple[float, int]] = []
        for position, document in enumerate(self._documents):
            if accept is not None and not accept(self.passages[position]):
                continue
            score = 0.0
            norm = K1 * (1 - B + B * self._lengths[position] / self._average_length)
            for term in query_terms:
                frequency = document.get(term, 0)
                if frequency:
                    score += self._idf[term] * frequency * (K1 + 1) / (frequency + norm)
            if score > 0:
                scored.append((score, position))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [self.passages[position] for _, position in scored[:limit]]

    def search_many(
        self,
        queries: Sequence[str],
        limit: int,
        accept: Callable[[Passage], bool] | None = None,
    ) -> list[Passage]:
        fused: dict[str, float] = {}
        found: dict[str, Passage] = {}
        for query in queries:
            for rank, passage in enumerate(self.search(query, limit, accept)):
                fused[passage.id] = fused.get(passage.id, 0.0) + 1 / (RANK_FUSION_OFFSET + rank)
                found[passage.id] = passage
        ranked = sorted(fused, key=lambda key: -fused[key])
        return [found[key] for key in ranked[:limit]]
