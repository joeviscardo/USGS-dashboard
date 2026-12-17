"""Find domains shaped like a roll-up platform: <brand><trade><suffix>.tld."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from . import config

_ALPHA = re.compile(r"[a-z]+")


def _longest_first(words):
    return sorted(set(words), key=len, reverse=True)


_SUFFIXES = _longest_first(config.SUFFIXES)
_FILLERS = _longest_first(config.FILLERS)
_TOKENS = sorted(
    ((tok, trade) for trade, toks in config.TRADES.items() for tok in toks),
    key=lambda pair: len(pair[0]),
    reverse=True,
)
_EXCLUDE = _longest_first(config.EXCLUDE)
_VOCAB = (
    set(config.WORD_PARTS) | set(config.FILLERS) | set(config.SUFFIXES)
    | {tok for toks in config.TRADES.values() for tok in toks}
)


def split_words(text: str) -> list[str]:
    """Split a compound like 'pestcontrol' into ['pest', 'control'].

    Uses the fewest pieces from the known vocabulary; anything it cannot
    split (a coined brand like 'guild') comes back whole.
    """
    if text in config.NO_SPLIT:
        return [text]
    n = len(text)
    best = [None] * (n + 1)
    best[0] = []
    for i in range(n):
        if best[i] is None:
            continue
        for j in range(i + 1, n + 1):
            piece = text[i:j]
            if piece == text or piece not in _VOCAB:
                continue  # look for a split into smaller known words
            if best[j] is None or len(best[i]) + 1 < len(best[j]):
                best[j] = best[i] + [piece]
    return best[n] if best[n] else [text]


def _display(word: str) -> str:
    return word.upper() if word in config.ACRONYMS else word.title()


@dataclass(frozen=True)
class Match:
    domain: str   # guildgaragegroup.com
    tld: str      # com
    label: str    # guildgaragegroup  (as registered, hyphens kept)
    brand: str    # guild
    token: str    # garage
    trade: str    # Garage Door
    filler: str   # words between trade and suffix, e.g. "services"
    suffix: str   # group  (space-separated when stacked: "holdings group")

    @property
    def words(self) -> list[str]:
        """The name as words: ['guild', 'garage', 'group']."""
        out = [self.brand] if self.brand else []
        for part in (self.token, self.filler, self.suffix):
            for w in part.split():
                out.extend(split_words(w))
        return out

    @property
    def name_guess(self) -> str:
        """Best guess at the company name: 'Guild Garage Group'."""
        return " ".join(_display(w) for w in self.words)

    @property
    def core_name(self) -> str:
        """The name without the holding-company suffix: 'Guild Garage'."""
        suffix = set(self.suffix.split())
        return " ".join(_display(w) for w in self.words if w not in suffix)

    @property
    def initials(self) -> str:
        """'GGG' for Guild Garage Group: how fund vehicles often get named."""
        return "".join(w[0] for w in self.words if w not in ("and", "of")).upper()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["name_guess"] = self.name_guess
        d["initials"] = self.initials
        return d


def _strip_end(text: str, words, limit: int):
    """Peel up to `limit` words off the end of text. Returns (rest, peeled)."""
    peeled = []
    for _ in range(limit):
        for w in words:
            if text.endswith(w) and len(text) > len(w):
                peeled.insert(0, w)
                text = text[: -len(w)]
                break
        else:
            break
    return text, peeled


def _excluded(stem: str, token: str) -> bool:
    return any(
        len(w) > len(token) and w.endswith(token) and stem.endswith(w)
        for w in _EXCLUDE
    )


def _find_trade(stem: str, label: str):
    """Longest trade token that ends `stem` and leaves a plausible brand."""
    for token, trade in _TOKENS:
        if not stem.endswith(token):
            continue
        brand = stem[: -len(token)]
        if brand and len(brand) < 3:
            continue  # "harbor" -> "h" + "arbor": not a brand
        if len(token) <= 3 and brand and f"-{token}" not in label:
            continue  # short tokens ("vet", "tax") need a clean boundary
        if _excluded(stem, token):
            continue
        return token, trade, brand
    return None


def match_domain(domain: str, tlds=("com",)) -> Match | None:
    """Return a Match if `domain` looks like <brand><trade><suffix>.<tld>."""
    d = domain.strip().lower().rstrip(".")
    if not d or "." not in d or d.startswith("xn--"):
        return None
    labels = d.split(".")
    tld = labels[-1]
    if tlds and tld not in tlds:
        return None
    label = labels[-2]
    compact = label.replace("-", "")
    if not _ALPHA.fullmatch(compact):
        return None

    rest, _ = _strip_end(compact, config.LEGAL_TAILS, 1)
    rest, suffixes = _strip_end(rest, _SUFFIXES, 2)
    if not suffixes:
        return None

    # Try the stem as-is, then with up to two filler words peeled off.
    attempts = [(rest, [])]
    r, fill = rest, []
    for _ in range(2):
        r, peeled = _strip_end(r, _FILLERS, 1)
        if not peeled:
            break
        fill = peeled + fill
        attempts.append((r, list(fill)))

    for stem, fillers in attempts:
        found = _find_trade(stem, label)
        if found:
            token, trade, brand = found
            return Match(
                domain=d, tld=tld, label=label, brand=brand, token=token,
                trade=trade, filler=" ".join(fillers), suffix=" ".join(suffixes),
            )
    return None


def scan(domains, tlds=("com",)):
    """Yield a Match for every roll-up-shaped domain in an iterable of names."""
    seen = set()
    for raw in domains:
        m = match_domain(raw, tlds)
        if m and m.domain not in seen:
            seen.add(m.domain)
            yield m
