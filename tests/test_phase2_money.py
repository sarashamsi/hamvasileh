from datetime import timedelta

from hamvasileh.domain import pricing
from hamvasileh.domain.enums import CouponKind, NotificationKind, PaymentType, RentalStatus
from hamvasileh.exceptions import (AppealError, CouponError, DateConflictError,
                                   PermissionDeniedError)
from tests.helpers import WorldTestCase

S = RentalStatus


class PricingTests(WorldTestCase):
    def test_pure_pricing_functions(self):
        self.assertEqual(pricing.rent_for(100_000, 7, 1_000, 2_500), 630_000)
        self.assertEqual(pricing.rent_for(100_000, 30, 1_000, 2_500), 2_250_000)
        self.assertEqual(pricing.late_fee(200_000, 2, 15_000, 500_000), 500_000)
        self.assertEqual(pricing.late_penalty_points(10, -5, -30), -30)
        self.assertEqual(pricing.insurance_premium(3_000_000, 300, 20_000), 90_000)
        terms = pricing.CouponTerms("percent", 50, max_discount=100_000)
        self.assertEqual(pricing.coupon_discount(600_000, terms), 100_000)
        with self.assertRaises(ValueError):
            pricing.settlement(100, 50, 1_000, damage=40, late=20)

    def test_weekly_discount_applied_on_request(self):
        r = self.w.request(days=7)
        self.assertEqual(r.rent_amount, 7 * 200_000 * 9 // 10)


class LateReturnTests(WorldTestCase):
    def test_overdue_sweep_late_fee_and_trust_penalty(self):
        w = self.w
        r = w.in_rental()
        w.clock.advance(days=6)                      # 3-day rental starting tomorrow -> 2 days late
        self.assertEqual(self.p.mark_overdue(), [r.id])
        self.assertEqual(self.p.get_rental(w.renter.id, r.id).status, S.OVERDUE)
        preview = self.p.late_preview(w.renter.id, r.id)
        self.assertEqual((preview.days_late, preview.late_fee), (2, 600_000))
        r = self.p.return_item(w.renter.id, r.id, w.sp.id, ["after.jpg"])
        self.assertEqual((r.status, r.late_fee), (S.RETURNED, 600_000))
        before = w.bal(w.renter)
        self.p.inspect_return(w.owner.id, r.id, intact=True, care_score=5)
        self.assertEqual(w.bal(w.renter) - before, 1_000_000 - 600_000)
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.LATE_FEE))

    def test_claim_limited_to_deposit_left_after_late_fee(self):
        w = self.w
        r = w.in_rental()
        w.clock.advance(days=6)
        r = self.p.return_item(w.renter.id, r.id, w.sp.id)
        with self.assertRaises(Exception):
            self.p.inspect_return(w.owner.id, r.id, intact=False, claimed_amount=500_000,
                                  evidence=["d.jpg"])


class ExtensionTests(WorldTestCase):
    def test_extension_charges_same_escrow_and_moves_end_date(self):
        w = self.w
        r = w.in_rental()
        ext = self.p.request_extension(w.renter.id, r.id, r.end_date + timedelta(days=2))
        self.assertEqual(ext.extra_rent, 400_000)
        self.p.decide_extension(w.owner.id, ext.id, True)
        r2 = self.p.get_rental(w.owner.id, r.id)
        self.assertEqual((r2.end_date, r2.rent_amount), (r.end_date + timedelta(days=2), 1_000_000))
        self.assertEqual(w.gateway.escrow_balance(r2.escrow_ref), 2_000_000)

    def test_extension_conflicts_with_next_booking(self):
        w = self.w
        r = w.in_rental()
        other = w.student("نیما", "09125555555", "9731055")
        w.fund(other, 5_000_000)
        nxt = self.p.request_rental(other.id, w.suitcase.id, r.end_date + timedelta(days=1),
                                    r.end_date + timedelta(days=3))
        self.p.decide_request(w.owner.id, nxt.id, True, safe_point_id=w.sp.id)
        with self.assertRaises(DateConflictError):
            self.p.request_extension(w.renter.id, r.id, r.end_date + timedelta(days=2))


class CouponTests(WorldTestCase):
    def test_apply_and_remove_coupon(self):
        w = self.w
        self.p.create_coupon(w.admin.id, "welcome", CouponKind.PERCENT, 50, max_discount=200_000)
        r = w.approved()
        r = self.p.apply_coupon(w.renter.id, r.id, "WELCOME")
        self.assertEqual((r.rent_amount, r.discount_amount), (400_000, 200_000))
        with self.assertRaises(CouponError):
            self.p.apply_coupon(w.renter.id, r.id, "WELCOME")
        r = self.p.remove_coupon(w.renter.id, r.id)
        self.assertEqual(r.rent_amount, 600_000)

    def test_coupon_per_user_limit_and_unknown(self):
        w = self.w
        bag = self.p.add_item(w.owner.id, "کیف", 100_000, 0, 1_000_000)
        self.p.create_coupon(w.admin.id, "ONCE", CouponKind.FIXED, 100_000)
        self.p.apply_coupon(w.renter.id, w.request().id, "ONCE")
        with self.assertRaises(CouponError):
            self.p.apply_coupon(w.renter.id, w.request(item=bag).id, "ONCE")
        with self.assertRaises(CouponError):
            self.p.apply_coupon(w.renter.id, w.request(item=bag).id, "NOPE")


class InsuranceAndLossTests(WorldTestCase):
    def test_insured_loss_pays_deposit_and_compensation(self):
        w = self.w
        w.gateway.top_up("platform", 5_000_000)               # insurance pool
        r = w.approved()
        r = self.p.add_insurance(w.renter.id, r.id)
        self.assertEqual(r.insurance_premium, 90_000)
        self.p.pay(w.renter.id, r.id)
        self.p.handover(w.owner.id, r.id, w.sp.id, ["a.jpg"])
        owner_before = w.bal(w.owner)
        self.p.report_loss(w.renter.id, r.id, "در مترو گم شد")
        report = self.p.resolve_loss(w.admin.id, r.id, confirmed=True)
        expected_comp = (3_000_000 - 1_000_000) * 7_000 // 10_000
        self.assertEqual(report.compensation, expected_comp)
        self.assertEqual(w.bal(w.owner) - owner_before, 540_000 + 1_000_000 + expected_comp)
        self.assertEqual(self.p.get_rental(w.admin.id, r.id).status, S.LOST)


class AppealTests(WorldTestCase):
    def test_renter_appeal_overturns_approved_damage(self):
        w = self.w
        second_admin = self.p.bootstrap_admin("مدیر دوم", "09100000001")
        r = w.under_review(claimed=400_000)
        self.p.admin_resolve(w.admin.id, r.id, True, 300_000)
        points_after_penalty = self.p.trust_summary(w.renter.id).points
        with self.assertRaises(AppealError):
            self.p.file_appeal(w.owner.id, r.id, "کم است")          # owner won, cannot appeal
        appeal = self.p.file_appeal(w.renter.id, r.id, "خسارت قبلی بود")
        with self.assertRaises(PermissionDeniedError):
            self.p.resolve_appeal(w.admin.id, appeal.id, True)    # same arbiter
        renter_before = w.bal(w.renter)
        self.p.resolve_appeal(second_admin.id, appeal.id, True)
        self.assertEqual(w.bal(w.renter) - renter_before, 300_000)
        self.assertGreater(self.p.trust_summary(w.renter.id).points, points_after_penalty)
        ledger = [p.type for p in self.p.wallet_history(w.renter.id)]
        self.assertIn(PaymentType.ADJUSTMENT, ledger)

    def test_appeal_deadline(self):
        w = self.w
        r = w.under_review()
        self.p.admin_resolve(w.admin.id, r.id, False)
        w.clock.advance(days=4)
        with self.assertRaises(AppealError):
            self.p.file_appeal(w.owner.id, r.id, "دیر")
