"""Phase 3: Q&A, wanted board, saved searches, waitlist, support, badges,
price advisor, views, preferences, leaderboard, impact, calendar export."""
from datetime import timedelta

from hamvasileh.domain.enums import (ItemCondition, NotificationKind, RentalStatus as S,
                                     TicketCategory, TicketStatus, WantedStatus)
from hamvasileh.exceptions import (DuplicateError, InvalidStateError, NotFoundError,
                                   PermissionDeniedError, ValidationError)
from hamvasileh.services.calendar_export import fold, ics_escape
from hamvasileh.services.matching import item_matches_text, relevance, tokenize

from .helpers import WorldTestCase


class QuestionTests(WorldTestCase):
    def test_ask_and_answer_notifies_both_sides(self):
        w = self.w
        q = self.p.ask_question(w.renter.id, w.drill.id, "مته هم دارد؟")
        self.assertTrue(w.notifier.of_kind(w.owner.id, NotificationKind.QUESTION_ASKED))
        q = self.p.answer_question(w.owner.id, q.id, "بله، ۱۰ عدد")
        self.assertTrue(q.is_answered)
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.QUESTION_ANSWERED))
        self.assertEqual(len(self.p.item_questions(w.renter.id, w.drill.id)), 1)

    def test_owner_cannot_ask_and_stranger_cannot_answer(self):
        w = self.w
        with self.assertRaises(ValidationError):
            self.p.ask_question(w.owner.id, w.drill.id, "؟")
        q = self.p.ask_question(w.renter.id, w.drill.id, "سالم است؟")
        with self.assertRaises(PermissionDeniedError):
            self.p.answer_question(w.renter.id, q.id, "بله")

    def test_other_university_cannot_ask(self):
        other = self.w.student("رضا", "09123333333", "9900001", uni=self.w.uni2)
        with self.assertRaises(PermissionDeniedError):
            self.p.ask_question(other.id, self.w.drill.id, "سلام")

    def test_hidden_questions_only_visible_to_owner(self):
        w = self.w
        q = self.p.ask_question(w.renter.id, w.drill.id, "متن نامناسب")
        self.p.hide_question(w.owner.id, q.id)
        self.assertEqual(self.p.item_questions(w.renter.id, w.drill.id), [])
        self.assertEqual(len(self.p.item_questions(w.owner.id, w.drill.id)), 1)
        with self.assertRaises(InvalidStateError):
            self.p.answer_question(w.owner.id, q.id, "پاسخ")

    def test_delete_only_unanswered_own_question(self):
        w = self.w
        q = self.p.ask_question(w.renter.id, w.drill.id, "قیمت قابل تخفیف است؟")
        self.assertEqual([x.id for x in self.p.unanswered_questions(w.owner.id)], [q.id])
        self.p.delete_question(w.renter.id, q.id)
        self.assertEqual(self.p.unanswered_questions(w.owner.id), [])
        q2 = self.p.ask_question(w.renter.id, w.drill.id, "رنگ؟")
        self.p.answer_question(w.owner.id, q2.id, "آبی")
        with self.assertRaises(InvalidStateError):
            self.p.delete_question(w.renter.id, q2.id)
        self.assertEqual(self.p.questions.answer_rate(w.owner.id), 100.0)

    def test_question_length_limit(self):
        with self.assertRaises(ValidationError):
            self.p.ask_question(self.w.renter.id, self.w.drill.id, "x" * 501)


class WantedTests(WorldTestCase):
    def test_new_matching_item_alerts_wanted_poster(self):
        w = self.w
        ad = self.p.post_wanted(w.renter.id, "پروژکتور", max_daily_price=500_000)
        w.notifier.clear()
        self.p.add_item(w.owner.id, "ویدئو پروژکتور اپسون", 200_000, 500_000, 4_000_000)
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.WANTED_MATCH))
        self.assertEqual(len(self.p.wanted_matches(w.renter.id, ad.id)), 1)

    def test_too_expensive_item_does_not_match(self):
        w = self.w
        self.p.post_wanted(w.renter.id, "پروژکتور", max_daily_price=100_000)
        w.notifier.clear()
        self.p.add_item(w.owner.id, "پروژکتور", 200_000, 500_000, 4_000_000)
        self.assertFalse(w.notifier.of_kind(w.renter.id, NotificationKind.WANTED_MATCH))

    def test_offer_and_close_fulfilled(self):
        w = self.w
        ad = self.p.post_wanted(w.renter.id, "دریل برای نصب قفسه")
        self.assertEqual([a.id for a in self.p.wanted_board(w.owner.id)], [ad.id])
        self.p.offer_for_wanted(w.owner.id, ad.id, w.drill.id)
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.WANTED_OFFER))
        with self.assertRaises(DuplicateError):
            self.p.offer_for_wanted(w.owner.id, ad.id, w.drill.id)
        self.assertEqual([i.id for i in self.p.wanted_offers(w.renter.id, ad.id)], [w.drill.id])
        ad = self.p.close_wanted(w.renter.id, ad.id, fulfilled=True)
        self.assertIs(ad.status, WantedStatus.FULFILLED)
        self.assertEqual(self.p.wanted_board(w.owner.id), [])
        with self.assertRaises(InvalidStateError):
            self.p.offer_for_wanted(w.owner.id, ad.id, w.suitcase.id)

    def test_cannot_offer_others_item_or_to_own_ad(self):
        w = self.w
        ad = self.p.post_wanted(w.renter.id, "چمدان")
        renter_item = self.p.add_item(w.renter.id, "کتاب", 0, 0, 100_000)
        with self.assertRaises(PermissionDeniedError):
            self.p.offer_for_wanted(w.owner.id, ad.id, renter_item.id)
        with self.assertRaises(ValidationError):
            self.p.offer_for_wanted(w.renter.id, ad.id, renter_item.id)

    def test_open_ads_limit_and_expiry(self):
        w = self.w
        for i in range(5):
            self.p.post_wanted(w.renter.id, f"وسیله {i}",
                               needed_to=w.clock.today() + timedelta(days=2))
        with self.assertRaises(ValidationError):
            self.p.post_wanted(w.renter.id, "یکی دیگر")
        w.clock.advance(days=5)
        self.assertEqual(len(self.p.wanted.expire_old()), 5)
        self.assertTrue(all(not a.is_open for a in self.p.my_wanted(w.renter.id)))

    def test_board_text_filter(self):
        w = self.w
        self.p.post_wanted(w.renter.id, "چادر کوهنوردی")
        self.p.post_wanted(w.renter.id, "ماشین حساب")
        self.assertEqual(len(self.p.wanted_board(w.owner.id, "چادر")), 1)


class SavedSearchTests(WorldTestCase):
    def test_alert_on_matching_new_item(self):
        w = self.w
        s = self.p.save_search(w.renter.id, "دوربین ارزان", query="دوربین", max_price=300_000)
        self.p.add_item(w.owner.id, "دوربین عکاسی", 250_000, 1_000_000, 4_000_000)
        self.p.add_item(w.owner.id, "دوربین حرفه‌ای", 900_000, 1_000_000, 4_000_000)
        alerts = w.notifier.of_kind(w.renter.id, NotificationKind.SAVED_SEARCH_MATCH)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(self.p.saved_search_list(w.renter.id)[0].match_count, 1)
        page = self.p.run_saved_search(w.renter.id, s.id)
        self.assertEqual([l.item.title for l in page.items], ["دوربین عکاسی"])

    def test_alerts_can_be_disabled_and_search_deleted(self):
        w = self.w
        s = self.p.save_search(w.renter.id, "رایگان", free_only=True)
        self.p.set_saved_search_alerts(w.renter.id, s.id, False)
        self.p.add_item(w.owner.id, "کتاب", 0, 0, 200_000)
        self.assertFalse(w.notifier.of_kind(w.renter.id, NotificationKind.SAVED_SEARCH_MATCH))
        with self.assertRaises(PermissionDeniedError):
            self.p.delete_saved_search(w.owner.id, s.id)
        self.p.delete_saved_search(w.renter.id, s.id)
        self.assertEqual(self.p.saved_search_list(w.renter.id), [])

    def test_empty_criteria_rejected(self):
        with self.assertRaises(ValidationError):
            self.p.save_search(self.w.renter.id, "هیچ")

    def test_category_criteria_includes_children(self):
        w = self.w
        root = self.p.add_category(w.admin.id, "ابزار")
        child = self.p.add_category(w.admin.id, "ابزار برقی", parent_id=root.id)
        self.p.save_search(w.renter.id, "ابزارها", category_id=root.id)
        self.p.add_item(w.owner.id, "فرز", 100_000, 300_000, 2_000_000, category_id=child.id)
        self.assertEqual(len(w.notifier.of_kind(w.renter.id,
                                                NotificationKind.SAVED_SEARCH_MATCH)), 1)


class WaitlistTests(WorldTestCase):
    def test_waitlist_notified_when_booking_cancelled(self):
        w = self.w
        r = w.approved()                      # suitcase booked (awaiting payment)
        third = w.student("نیما", "09124444444", "9731003")
        entry = self.p.join_waitlist(third.id, w.suitcase.id, w.start, w.start + timedelta(days=2))
        self.assertEqual(self.p.waitlist.position(third.id, w.suitcase.id), 1)
        self.p.cancel_rental(w.renter.id, r.id)
        self.assertTrue(w.notifier.of_kind(third.id, NotificationKind.WAITLIST_OPEN))
        self.assertTrue(self.p.my_waitlist(third.id)[0].notified)
        self.assertIsNone(self.p.waitlist.position(third.id, w.suitcase.id))
        self.assertEqual(entry.item_id, w.suitcase.id)

    def test_cannot_join_when_free_or_twice(self):
        w = self.w
        with self.assertRaises(ValidationError):
            self.p.join_waitlist(w.renter.id, w.suitcase.id, w.start, w.start + timedelta(days=1))
        self.p.add_blackout(w.owner.id, w.suitcase.id, w.start, w.start + timedelta(days=5))
        self.p.join_waitlist(w.renter.id, w.suitcase.id, w.start, w.start + timedelta(days=1))
        with self.assertRaises(DuplicateError):
            self.p.join_waitlist(w.renter.id, w.suitcase.id, w.start, w.start + timedelta(days=1))
        self.assertEqual(len(self.p.item_waitlist(w.owner.id, w.suitcase.id)), 1)
        self.p.leave_waitlist(w.renter.id, w.suitcase.id)
        with self.assertRaises(NotFoundError):
            self.p.leave_waitlist(w.renter.id, w.suitcase.id)

    def test_relisting_wakes_waitlist(self):
        w = self.w
        self.p.set_item_listed(w.owner.id, w.suitcase.id, False)
        self.p.join_waitlist(w.renter.id, w.suitcase.id, w.start, w.start + timedelta(days=1))
        self.p.set_item_listed(w.owner.id, w.suitcase.id, True)
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.WAITLIST_OPEN))

    def test_cleanup_drops_past_entries(self):
        w = self.w
        self.p.set_item_listed(w.owner.id, w.suitcase.id, False)
        self.p.join_waitlist(w.renter.id, w.suitcase.id, w.start, w.start + timedelta(days=1))
        w.clock.advance(days=10)
        self.assertEqual(self.p.waitlist.cleanup(), 1)


class SupportTests(WorldTestCase):
    def test_ticket_lifecycle(self):
        w = self.w
        t = self.p.open_ticket(w.renter.id, "مشکل پرداخت", "پول کم شد ولی ثبت نشد",
                               TicketCategory.PAYMENT, priority=1)
        self.assertEqual([x.id for x in self.p.support_queue(w.admin.id)], [t.id])
        self.p.reply_ticket(w.admin.id, t.id, "بررسی شد، برگشت داده شد.")
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.SUPPORT_REPLY))
        t = self.p.my_tickets(w.renter.id)[0]
        self.assertIs(t.status, TicketStatus.ANSWERED)
        self.assertEqual(t.assigned_to, w.admin.id)
        self.p.reply_ticket(w.renter.id, t.id, "ممنون")
        self.assertIs(self.p.my_tickets(w.renter.id)[0].status, TicketStatus.PENDING)
        with self.assertRaises(InvalidStateError):
            self.p.rate_ticket(w.renter.id, t.id, 5)
        self.p.close_ticket(w.renter.id, t.id)
        self.p.rate_ticket(w.renter.id, t.id, 5)
        self.assertEqual(len(self.p.ticket_thread(w.renter.id, t.id)), 3)
        stats = self.p.support_stats(w.admin.id)
        self.assertEqual(stats.avg_satisfaction, 5.0)
        with self.assertRaises(InvalidStateError):
            self.p.reply_ticket(w.renter.id, t.id, "باز هم")

    def test_privacy_and_rental_link(self):
        w = self.w
        t = self.p.open_ticket(w.renter.id, "سؤال", "متن")
        with self.assertRaises(PermissionDeniedError):
            self.p.ticket_thread(w.owner.id, t.id)
        r = w.request()
        stranger = w.student("مینا", "09125555555", "9731009")
        with self.assertRaises(PermissionDeniedError):
            self.p.open_ticket(stranger.id, "x", "y", rental_id=r.id)
        with self.assertRaises(PermissionDeniedError):
            self.p.support_queue(w.renter.id)

    def test_queue_ordering_by_priority(self):
        w = self.w
        low = self.p.open_ticket(w.renter.id, "کم", "x", priority=3)
        high = self.p.open_ticket(w.owner.id, "زیاد", "x", priority=1)
        self.assertEqual([t.id for t in self.p.support_queue(w.admin.id)], [high.id, low.id])


class BadgeAndLeaderboardTests(WorldTestCase):
    def _complete(self):
        r = self.w.settled()
        self.p.rate(self.w.renter.id, r.id, 5)
        return self.p.rate(self.w.owner.id, r.id, 5)

    def test_badges_awarded_once_on_completion(self):
        w = self.w
        self.assertIs(self._complete().status, S.COMPLETED)
        earned = {b.code for b in self.p.badges_of(w.renter.id) if b.earned}
        self.assertIn("first_rent", earned)
        self.assertIn("first_lend", {b.code for b in self.p.badges_of(w.owner.id) if b.earned})
        self.assertEqual(self.p.evaluate_badges(w.renter.id), [])   # no duplicates
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.BADGE_EARNED))

    def test_shop_owner_badge_after_five_items(self):
        w = self.w
        for i in range(3):
            self.p.add_item(w.owner.id, f"وسیله {i}", 10_000, 0, 100_000)
        self.assertIn("shop_owner", {b.code for b in self.p.badges_of(w.owner.id) if b.earned})

    def test_leaderboards(self):
        w = self.w
        self._complete()
        lenders = self.p.leaderboard_lenders(w.renter.id)
        self.assertEqual([(r.rank, r.user_id) for r in lenders], [(1, w.owner.id)])
        self.assertEqual(self.p.leaderboard.my_rank(w.owner.id), 1)
        self.assertIsNone(self.p.leaderboard.my_rank(w.renter.id))
        self.assertEqual(self.p.leaderboard_rated(w.owner.id, min_reviews=1)[0].score, 5.0)
        self.assertTrue(self.p.leaderboard_trusted(w.owner.id))
        unis = self.p.university_ranking()
        self.assertEqual(unis[0].university_id, w.uni.id)
        self.assertEqual(unis[0].completed_rentals, 1)

    def test_impact(self):
        w = self.w
        self._complete()
        imp = self.p.my_impact(w.renter.id)
        self.assertEqual(imp.rentals, 1)
        self.assertEqual(imp.shared_days, 3)
        self.assertEqual(imp.money_saved, w.suitcase.value - 600_000)
        self.assertGreater(imp.co2_kg, 0)
        self.assertEqual(self.p.platform_impact(w.admin.id).rentals, 1)
        with self.assertRaises(PermissionDeniedError):
            self.p.platform_impact(w.renter.id)


class PriceAdvisorTests(WorldTestCase):
    def test_rule_based_suggestion_scales_with_condition(self):
        new = self.p.suggest_price(2_000_000, condition=ItemCondition.NEW)
        worn = self.p.suggest_price(2_000_000, condition=ItemCondition.WORN)
        self.assertEqual(new.basis, "rule")
        self.assertGreater(new.daily_mid, worn.daily_mid)
        self.assertLessEqual(new.daily_low, new.daily_mid)
        self.assertLessEqual(new.daily_mid, new.daily_high)
        self.assertLessEqual(new.deposit, 2_000_000)
        self.assertEqual(new.daily_mid % 10_000, 0)

    def test_market_based_with_comparables(self):
        w = self.w
        for price in (100_000, 120_000):
            self.p.add_item(w.owner.id, "دوربین", price, 500_000, 4_000_000)
        s = self.p.suggest_price(4_000_000, title="دوربین")
        self.assertEqual(s.basis, "market")
        self.assertEqual(s.comparables, 2)
        self.assertEqual(s.daily_mid, 110_000)

    def test_check_item_verdicts(self):
        w = self.w
        cheap = self.p.add_item(w.owner.id, "اسکیت", 10_000, 0, 5_000_000)
        self.assertEqual(self.p.check_item_price(w.owner.id, cheap.id).verdict, "cheap")
        free = self.p.add_item(w.owner.id, "کتاب", 0, 0, 100_000)
        self.assertEqual(self.p.check_item_price(w.owner.id, free.id).verdict, "free")
        with self.assertRaises(PermissionDeniedError):
            self.p.check_item_price(w.renter.id, free.id)


class ViewTests(WorldTestCase):
    def test_views_dedupe_and_recently_viewed(self):
        w = self.w
        self.p.view_item(w.renter.id, w.drill.id)
        self.p.view_item(w.renter.id, w.drill.id)          # within the dedupe window
        self.p.view_item(w.owner.id, w.drill.id)           # owner views are ignored
        self.assertEqual(self.p.views.view_count(w.drill.id), 1)
        w.clock.advance(hours=2)
        self.p.view_item(w.renter.id, w.suitcase.id)
        self.p.view_item(w.renter.id, w.drill.id)
        self.assertEqual([i.id for i in self.p.recently_viewed(w.renter.id)],
                         [w.drill.id, w.suitcase.id])
        # the drill is above the renter's trust cap, so only the suitcase trends for them
        self.assertEqual([l.item.id for l in self.p.trending_items(w.renter.id)],
                         [w.suitcase.id])
        self.assertEqual(self.p.clear_view_history(w.renter.id), 3)
        self.assertEqual(self.p.recently_viewed(w.renter.id), [])

    def test_item_page_bundle(self):
        w = self.w
        self.p.ask_question(w.renter.id, w.drill.id, "سؤال")
        page = self.p.view_item(w.renter.id, w.drill.id)
        self.assertEqual(page["item"].id, w.drill.id)
        self.assertEqual(page["owner"].user_id, w.owner.id)
        self.assertEqual(len(page["questions"]), 1)
        self.assertFalse(page["is_favorite"])

    def test_owner_insights_conversion(self):
        w = self.w
        self.p.view_item(w.renter.id, w.suitcase.id)
        w.request()
        ins = {i.item_id: i for i in self.p.item_insights(w.owner.id)}
        self.assertEqual(ins[w.suitcase.id].conversion, 100.0)
        self.assertEqual(ins[w.drill.id].views, 0)


class PreferenceTests(WorldTestCase):
    def test_muted_kind_skips_external_channel_but_not_inbox(self):
        w = self.w
        self.p.mute_notifications(w.owner.id, NotificationKind.QUESTION_ASKED)
        w.notifier.clear()
        self.p.ask_question(w.renter.id, w.drill.id, "سلام")
        self.assertFalse(w.notifier.of_kind(w.owner.id, NotificationKind.QUESTION_ASKED))
        inbox = self.p.notifications(w.owner.id)
        self.assertEqual(inbox[0].kind, NotificationKind.QUESTION_ASKED)
        self.p.unmute_notifications(w.owner.id, NotificationKind.QUESTION_ASKED)
        self.assertEqual(self.p.muted_notifications(w.owner.id), [])

    def test_mandatory_kinds_cannot_be_muted(self):
        with self.assertRaises(ValidationError):
            self.p.mute_notifications(self.w.renter.id, NotificationKind.PAYMENT_FAILED)
        self.assertNotIn(NotificationKind.PAYMENT_FAILED, self.p.preferences.mutable_kinds())


class CalendarAndHomeTests(WorldTestCase):
    def test_ics_contains_both_events(self):
        w = self.w
        r = w.active()
        ics = self.p.rental_calendar_ics(w.renter.id, r.id)
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR"))
        self.assertEqual(ics.count("BEGIN:VEVENT"), 2)
        self.assertIn(w.start.strftime("%Y%m%d"), ics)
        self.assertIn("\r\n", ics)
        self.assertEqual(self.p.my_calendar_ics(w.owner.id).count("BEGIN:VEVENT"), 2)
        with self.assertRaises(PermissionDeniedError):
            self.p.rental_calendar_ics(w.student("x", "09126666666", "9731010").id, r.id)

    def test_ics_helpers(self):
        self.assertEqual(ics_escape("a,b;c"), "a\\,b\\;c")
        lines = fold("X" * 200)
        self.assertTrue(all(len(l.encode()) <= 75 for l in lines))
        self.assertTrue(all(l.startswith(" ") for l in lines[1:]))

    def test_home_summary(self):
        w = self.w
        w.request()
        home = self.p.home(w.owner.id)
        self.assertEqual(home["pending_requests"], 1)
        self.assertEqual(home["open_as_owner"], 1)
        self.assertGreaterEqual(home["unread_notifications"], 1)


class MatchingTests(WorldTestCase):
    def test_tokenize_and_match(self):
        self.assertEqual(tokenize("دریل و مته"), ["دریل", "مته"])
        self.assertTrue(item_matches_text(self.w.drill, "دريل"))   # Arabic ya normalized
        self.assertFalse(item_matches_text(self.w.drill, "چمدان"))
        self.assertEqual(relevance(self.w.drill, "دریل"), 1.0)
        self.assertEqual(relevance(self.w.drill, ""), 0.0)


class ItemConditionTests(WorldTestCase):
    def test_condition_and_location_are_stored_and_editable(self):
        w = self.w
        it = self.p.add_item(w.owner.id, "لپ‌تاپ", 300_000, 2_000_000, 20_000_000,
                             condition=ItemCondition.LIKE_NEW, location_note="خوابگاه ۳")
        self.assertIs(self.p.catalog.get_item(it.id).condition, ItemCondition.LIKE_NEW)
        it = self.p.update_item(w.owner.id, it.id, condition=ItemCondition.FAIR)
        self.assertIs(it.condition, ItemCondition.FAIR)
        with self.assertRaises(ValidationError):
            self.p.update_item(w.owner.id, it.id, condition="bad")
        self.assertEqual(self.p.catalog.get_item(it.id).location_note, "خوابگاه ۳")

