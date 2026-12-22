"""Fair-price suggestions for second-hand items.

The advisor blends two signals:
1. a rule of thumb: the daily price is a small share of the item's value,
   scaled by the declared condition (a worn item rents for less);
2. comparable listings on the platform (same category or similar title and
   a value within 0.5x..2x), whose median price/value ratio is used.
"""
from dataclasses import dataclass
from statistics import median
from typing import List, Optional

from ..domain.enums import ItemCondition
from ..domain.models import Item
from ..exceptions import ValidationError
from .common import get_owned_item, require_positive_int
from .context import BaseService
from .matching import overlap, tokenize

# basis points of the value per day, by condition grade (5 = new .. 1 = worn)
BASE_DAILY_BPS = {5: 300, 4: 250, 3: 200, 2: 150, 1: 100}
DEPOSIT_SHARE_BPS = 3_000           # suggested deposit = 30 % of the value
MIN_COMPARABLES = 2


@dataclass(frozen=True)
class PriceSuggestion:
    daily_low: int
    daily_mid: int
    daily_high: int
    deposit: int
    comparables: int
    basis: str               # "rule" or "market"


@dataclass(frozen=True)
class PriceCheck:
    item_id: int
    current: int
    suggestion: PriceSuggestion
    verdict: str             # "cheap" / "fair" / "expensive" / "free"
    message: str


class PriceAdvisor(BaseService):
    def suggest(self, value: int, category_id: Optional[int] = None,
                condition: ItemCondition = ItemCondition.GOOD, title: str = "",
                exclude_item_id: Optional[int] = None) -> PriceSuggestion:
        require_positive_int(value, "ارزش وسیله")
        if not isinstance(condition, ItemCondition):
            raise ValidationError("وضعیت ظاهری وسیله نامعتبر است.")
        comps = self.comparables(value, category_id, title, exclude_item_id)
        ratios = [c.daily_price / c.value for c in comps if c.value and c.daily_price > 0]
        if len(ratios) >= MIN_COMPARABLES:
            # market median, nudged by this item's condition relative to "good"
            factor = BASE_DAILY_BPS[condition.grade] / BASE_DAILY_BPS[3]
            mid, basis = median(ratios) * value * factor, "market"
        else:
            mid, basis = value * BASE_DAILY_BPS[condition.grade] / 10_000, "rule"
        step = self.ctx.settings.price_round_to
        mid_r = self._round(mid, step)
        return PriceSuggestion(
            daily_low=self._round(mid * 0.75, step), daily_mid=mid_r,
            daily_high=self._round(mid * 1.3, step),
            deposit=min(value, max(self._round(value * DEPOSIT_SHARE_BPS / 10_000, step),
                                   mid_r * 3)),
            comparables=len(comps), basis=basis)

    def comparables(self, value: int, category_id: Optional[int] = None, title: str = "",
                    exclude_item_id: Optional[int] = None) -> List[Item]:
        words = tokenize(title)
        with self._uow() as uow:
            pool = uow.items.search()
        out = []
        for it in pool:
            if it.id == exclude_item_id or not (value / 2 <= it.value <= value * 2):
                continue
            same_cat = category_id is not None and it.category_id == category_id
            similar = bool(words) and overlap(words, tokenize(it.title)) > 0
            if same_cat or similar:
                out.append(it)
        return out

    def check_item(self, owner_id: int, item_id: int) -> PriceCheck:
        with self._uow() as uow:
            item = get_owned_item(uow, owner_id, item_id)
        sug = self.suggest(item.value, item.category_id, item.condition, item.title,
                           exclude_item_id=item.id)
        if item.daily_price == 0:
            verdict, msg = "free", "قرض رایگان؛ برای جامعهٔ دانشگاه عالی است!"
        elif item.daily_price < sug.daily_low:
            verdict, msg = "cheap", "قیمت شما از بازه پیشنهادی پایین‌تر است."
        elif item.daily_price > sug.daily_high:
            verdict, msg = "expensive", "قیمت شما از بازه پیشنهادی بالاتر است؛ احتمال اجاره کمتر می‌شود."
        else:
            verdict, msg = "fair", "قیمت شما منصفانه است."
        return PriceCheck(item.id, item.daily_price, sug, verdict, msg)

    @staticmethod
    def _round(amount: float, step: int) -> int:
        return max(step, int(round(amount / step)) * step)
