from datetime import timedelta

from hamvasileh.domain.enums import NotificationKind, ReportReason, RentalStatus, SortOrder
from hamvasileh.exceptions import (BlockedError, DateConflictError, DuplicateError,
                                   HandoverCodeError, SuspendedError, ValidationError)
from hamvasileh.integrations.mocks import SequentialCodeGenerator
from hamvasileh.services.search import SearchFilters
from tests.helpers import World, WorldTestCase


class HandoverCodeTests(WorldTestCase):
    def setUp(self):
        self.w = World(settings=None)
        p = self.w.p
        p.ctx.settings = p.ctx.settings.with_overrides(require_handover_code=True)
        p.ctx.codes = SequentialCodeGenerator()
        self.p = p

    def test_code_required_and_attempts_counted(self):
        w = self.w
        r = w.active()
        code = self.p.handover_code(w.renter.id, r.id)
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.HANDOVER_CODE))
        with self.assertRaises(HandoverCodeError):
            self.p.handover(w.owner.id, r.id, w.sp.id, ["a.jpg"], code="000000")
        self.assertEqual(self.p.codes.attempts_left(r.id), 4)
        r = self.p.handover(w.owner.id, r.id, w.sp.id, ["a.jpg"], code=code)
        self.assertEqual(r.status, RentalStatus.IN_RENTAL)


class ReferralTests(WorldTestCase):
    def test_referrer_rewarded_after_first_completed_rental(self):
        w = self.w
        code = self.p.referral_code(w.owner.id)
        w.verifier.register_student(w.uni.id, "9731077", "09127777777")
        friend = self.p.register_with_referral("دوست", "09127777777", "9731077", w.uni.id, code)
        self.p.verify_identity(friend.id)
        w.fund(friend, 5_000_000)
        before = self.p.trust_summary(w.owner.id).points
        r = w.settled(renter=friend)
        self.p.rate(friend.id, r.id, 5)
        self.p.rate(w.owner.id, r.id, 5)
        self.assertEqual(self.p.trust_summary(w.owner.id).points, before + 10)
        self.assertEqual(self.p.referral_stats(w.owner.id)["rewarded"], 1)

    def test_invalid_referral_code(self):
        with self.assertRaises(Exception):
            self.p.register_with_referral("x", "09127777778", "1", self.w.uni.id, "HVZZZZ")


class AvailabilityTests(WorldTestCase):
    def test_blackout_blocks_requests_and_calendar(self):
        w = self.w
        self.p.add_blackout(w.owner.id, w.suitcase.id, w.start, w.start + timedelta(days=2), "امتحان")
        with self.assertRaises(DateConflictError):
            w.request()
        cal = self.p.item_calendar(w.suitcase.id, w.start, 3)
        self.assertEqual([d.state for d in cal], ["blackout", "blackout", "free"])
        self.assertEqual(self.p.next_free_window(w.suitcase.id, 2), w.start + timedelta(days=2))

    def test_max_rental_days(self):
        with self.assertRaises(ValidationError):
            self.w.request(days=61)


class ModerationTests(WorldTestCase):
    def test_block_prevents_requests_and_messages(self):
        w = self.w
        r = w.request()
        self.p.block_user(w.owner.id, w.renter.id)
        with self.assertRaises(BlockedError):
            w.request(item=w.drill)
        with self.assertRaises(BlockedError):
            self.p.send_message(w.renter.id, r.id, "سلام")
        self.p.unblock_user(w.owner.id, w.renter.id)
        self.p.send_message(w.renter.id, r.id, "سلام")

    def test_auto_suspension_after_three_reporters(self):
        w = self.w
        reporters = [w.owner, w.student("ر۱", "09126000001", "96001"),
                     w.student("ر۲", "09126000002", "96002")]
        for rep in reporters:
            self.p.report_user(rep.id, w.renter.id, ReportReason.NO_SHOW)
        with self.assertRaises(DuplicateError):
            self.p.report_user(w.owner.id, w.renter.id, ReportReason.SPAM)
        with self.assertRaises(SuspendedError):
            w.request()
        self.p.unsuspend_user(w.admin.id, w.renter.id)
        w.request()


class MessagingAndInboxTests(WorldTestCase):
    def test_phone_numbers_blocked_and_thread_read(self):
        w = self.w
        r = w.request()
        with self.assertRaises(ValidationError):
            self.p.send_message(w.renter.id, r.id, "زنگ بزن 0912 123 4567")
        self.p.send_message(w.renter.id, r.id, "کی تحویل می‌دهید؟")
        self.assertEqual(self.p.unread_messages(w.owner.id), 1)
        self.assertEqual(len(self.p.message_thread(w.owner.id, r.id)), 1)
        self.assertEqual(self.p.unread_messages(w.owner.id), 0)

    def test_inbox_persists_notifications(self):
        w = self.w
        w.request()
        unread = self.p.notifications(w.owner.id, unread_only=True)
        self.assertTrue(any(e.kind is NotificationKind.REQUEST_RECEIVED for e in unread))
        self.assertGreaterEqual(self.p.mark_all_notifications_read(w.owner.id), 1)
        self.assertEqual(self.p.notifications(w.owner.id, unread_only=True), [])


class SearchFavoritesAnalyticsTests(WorldTestCase):
    def test_advanced_search_sort_filter_and_paging(self):
        w = self.w
        page = self.p.advanced_search(w.renter.id, sort=SortOrder.PRICE_DESC,
                                      include_locked=True, per_page=1)
        self.assertEqual((page.items[0].item.title, page.total, page.pages), ("دریل", 2, 2))
        page = self.p.advanced_search(w.renter.id, SearchFilters(max_price=250_000))
        self.assertEqual([l.item.title for l in page.items], ["چمدان"])
        self.assertEqual(self.p.search_suggestions(w.renter.id, "چم"), ["چمدان"])

    def test_favorite_notified_when_relisted(self):
        w = self.w
        self.p.add_favorite(w.renter.id, w.suitcase.id)
        self.p.set_item_listed(w.owner.id, w.suitcase.id, False)
        self.p.set_item_listed(w.owner.id, w.suitcase.id, True)
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.FAVORITE_AVAILABLE))
        self.assertFalse(self.p.toggle_favorite(w.renter.id, w.suitcase.id))

    def test_dashboard_export_and_audit(self):
        w = self.w
        r = w.settled()
        d = self.p.dashboard(w.admin.id)
        self.assertEqual((d.rentals, d.platform_fees, d.completion_rate), (1, 60_000, 100.0))
        rows = self.p.exports.parse_csv(self.p.export_rentals_csv(w.admin.id))
        self.assertEqual(rows[0]["status"], "settled")
        actions = [e.action.value for e in self.p.rental_history(w.renter.id, r.id)]
        self.assertEqual(actions[:3], ["create", "decide", "pay"])
        self.assertEqual(self.p.funnel(w.admin.id)["settled"], 1)
        self.assertIn('"rentals"', self.p.export_my_data(w.renter.id))
        self.assertEqual(self.p.wallet_summary(w.owner.id).earned, 540_000)
