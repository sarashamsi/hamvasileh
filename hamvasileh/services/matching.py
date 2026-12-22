"""Lightweight Persian-aware text matching shared by wanted ads, saved
searches and the price advisor (no external search engine needed)."""
from typing import Iterable, List, Optional, Set

from ..domain.models import Item
from ..utils import normalize_fa

# very common words that carry no meaning for matching
STOP_WORDS: Set[str] = {
    "و", "یا", "با", "برای", "از", "به", "در", "که", "این", "آن", "یک", "دو",
    "را", "تا", "نو", "سالم", "the", "a", "an", "for", "of", "and",
}


def tokenize(text: str, min_length: int = 2) -> List[str]:
    """Normalized, de-duplicated tokens without stop words."""
    words = normalize_fa(text).replace("-", " ").replace("،", " ").replace(",", " ").split()
    out = [w for w in words if len(w) >= min_length and w not in STOP_WORDS]
    return list(dict.fromkeys(out))


def overlap(a: Iterable[str], b: Iterable[str]) -> int:
    return len(set(a) & set(b))


def item_tokens(item: Item) -> Set[str]:
    return set(tokenize(item.title)) | set(tokenize(item.description))


def item_matches_text(item: Item, text: str) -> bool:
    """True when every token of ``text`` occurs (as a substring) in the item's
    title or description; an empty text matches everything."""
    wanted = tokenize(text)
    if not wanted:
        return True
    haystack = normalize_fa(item.title + " " + item.description)
    return all(w in haystack for w in wanted)


def relevance(item: Item, text: str) -> float:
    """0..1 share of query tokens found in the item (title hits count double)."""
    wanted = tokenize(text)
    if not wanted:
        return 0.0
    title = normalize_fa(item.title)
    desc = normalize_fa(item.description)
    score = sum(2 if w in title else 1 if w in desc else 0 for w in wanted)
    return round(score / (2 * len(wanted)), 3)


def price_ok(item: Item, max_price: Optional[int], free_only: bool = False) -> bool:
    if free_only and item.daily_price != 0:
        return False
    return max_price is None or item.daily_price <= max_price
