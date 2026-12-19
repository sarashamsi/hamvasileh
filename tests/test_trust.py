from datetime import timedelta

from hamvasileh.config import Settings
from hamvasileh.domain.enums import NotificationKind
from hamvasileh.exceptions import TrustLevelError, ValidationError
from tests.helpers import World, WorldTestCase


class TrustTests(WorldTestCase):
    def test_new_user_capped_at_level_one(self):
        w = self.w
        s = self.p.trust_summary(w.renter.id)
        self.assertEqual((s.level, s.points, s.good_rentals, s.max_item_value), (1, 0, 0, 5_000_000))
        with self.assertRaises(TrustLevelError):
            w.request(item=w.drill)

    def test_upgrade_unlocks_item_and_notifies(self):
        w = self.w
        w.settled(care=5)
        s = self.p.trust_summary(w.renter.id)
        self.assertEqual((s.level, s.points, s.good_rentals), (2, 30, 1))
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.TRUST_UP))
        self.assertIsNotNone(w.request(item=w.drill))  # 12M now within the 20M cap

    def test_low_care_score_gives_no_upgrade(self):
        w = self.w
        w.settled(care=3)
        s = self.p.trust_summary(w.renter.id)
        self.assertEqual((s.level, s.points, s.good_rentals), (1, 0, 0))

    def test_care_score_penalties_never_go_below_zero(self):
        w = self.w
        w.settled(care=1)
        self.assertEqual(self.p.trust_summary(w.renter.id).points, 0)

    def test_level_requires_points_and_good_rentals(self):
        w = self.w
        # one 5-star rental = 30 points (>= level-3 minimum of 8) but only 1 good rental (< 3)
        w.settled(care=5)
        self.assertEqual(self.p.trust_summary(w.renter.id).level, 2)

    def test_damage_confirmed_drops_level_and_halves_good_rentals(self):
        w = self.w
        w.settled(care=5)                       # level 2, 30 pts, 1 good
        w.settled(care=4)                       # +20 -> 50 pts, 2 good
        self.assertEqual(self.p.trust_summary(w.renter.id).good_rentals, 2)
        self.p.update_trust(w.renter.id, w.owner.id, damage_confirmed=True)
        s = self.p.trust_summary(w.renter.id)
        self.assertEqual((s.points, s.good_rentals, s.level), (0, 1, 1))  # 50-60 -> 0; 2//2 = 1
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.TRUST_DOWN))

    def test_positive_points_from_same_owner_count_only_twice(self):
        w = self.w
        for _ in range(3):
            w.settled(care=5)
        s = self.p.trust_summary(w.renter.id)
        self.assertEqual((s.points, s.good_rentals), (60, 2))

    def test_positive_limit_is_per_owner(self):
        w = self.w
        for _ in range(2):
            w.settled(care=5)
        other_owner = w.student("مریم", "09123555555", "9731102")
        item = self.p.add_item(other_owner.id, "پروژکتور", 100_000, 500_000, 2_000_000)
        r = self.p.request_rental(w.renter.id, item.id, w.start, w.start + timedelta(days=1))
        self.p.decide_request(other_owner.id, r.id, True, safe_point_id=w.sp.id)
        self.p.pay(w.renter.id, r.id)
        self.p.handover(other_owner.id, r.id, w.sp.id, ["a.jpg"])
        self.p.return_item(w.renter.id, r.id, w.sp.id)
        self.p.inspect_return(other_owner.id, r.id, intact=True, care_score=5)
        self.assertEqual(self.p.trust_summary(w.renter.id).points, 90)

    def test_care_score_is_mandatory_and_validated(self):
        w = self.w
        r = w.returned()
        for bad in (None, 0, 6, True, "5"):
            with self.assertRaises(ValidationError):
                self.p.inspect_return(w.owner.id, r.id, intact=True, care_score=bad)

    def test_cap_is_rechecked_at_approval(self):
        w = self.w
        w.settled(care=5)                       # level 2
        r = w.request(item=w.drill)             # allowed at request time
        self.p.update_trust(w.renter.id, w.owner.id, damage_confirmed=True)  # drops to level 1
        with self.assertRaises(TrustLevelError):
            self.p.decide_request(w.owner.id, r.id, True, safe_point_id=w.sp.id)

    def test_search_hides_or_locks_expensive_items(self):
        w = self.w
        names = [l.item.title for l in self.p.search_items(w.renter.id)]
        self.assertEqual(names, ["چمدان"])
        listings = {l.item.title: l for l in self.p.search_items(w.renter.id, include_locked=True)}
        self.assertTrue(listings["دریل"].locked)
        self.assertFalse(listings["چمدان"].locked)
        w.settled(care=5)
        names = sorted(l.item.title for l in self.p.search_items(w.renter.id))
        self.assertEqual(names, ["دریل", "چمدان"])

    def test_search_scope_and_filters(self):
        w = self.w
        self.assertEqual(self.p.search_items(w.owner.id), [])            # own items excluded
        outsider = w.student("بیرونی", "09123444444", "8800001", uni=w.uni2)
        self.assertEqual(self.p.search_items(outsider.id), [])           # other university
        self.assertEqual([l.item.title for l in self.p.search_items(w.renter.id, query="چم")], ["چمدان"])
        self.assertEqual(self.p.search_items(w.renter.id, query="ماشین"), [])
        cat = self.p.add_category(w.admin.id, "ابزار")
        tool = self.p.add_item(w.owner.id, "آچار", 10_000, 50_000, 300_000, category_id=cat.id)
        self.assertEqual([l.item.id for l in self.p.search_items(w.renter.id, category_id=cat.id)],
                         [tool.id])

    def test_custom_settings_are_respected(self):
        w2 = World(settings=Settings(platform_fee_bps=1500, max_positive_per_owner=1))
        r = w2.settled(care=5)
        self.assertEqual(r.platform_fee, 90_000)           # 15 % of 600,000
        w2.settled(care=5)
        self.assertEqual(w2.p.trust_summary(w2.renter.id).points, 30)  # second positive not counted

    def test_summary_shows_progress_to_next_level(self):
        w = self.w
        w.settled(care=5)
        s = self.p.trust_summary(w.renter.id)
        self.assertEqual((s.next_level, s.points_to_next, s.good_rentals_to_next), (3, 0, 2))
