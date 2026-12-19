from datetime import timedelta

from hamvasileh.domain.enums import (NotificationKind, PaymentStatus, PaymentType, RentalStatus)
from hamvasileh.exceptions import (DateConflictError, InvalidStateError, PaymentFailedError,
                                   PermissionDeniedError, ValidationError)
from tests.helpers import WorldTestCase

S = RentalStatus


class RentalFlowTests(WorldTestCase):
    def test_happy_path_money_flow(self):
        w = self.w
        r = w.settled(care=5)
        self.assertEqual(r.status, S.SETTLED)
        self.assertEqual(r.rent_amount, 600_000)
        self.assertEqual(r.platform_fee, 60_000)
        self.assertEqual(w.bal(w.owner), 540_000)
        self.assertEqual(w.platform_bal(), 60_000)
        self.assertEqual(w.bal(w.renter), 4_400_000)
        self.assertEqual(w.gateway.escrows, {})  # nothing left in escrow
        # conservation of money
        self.assertEqual(w.bal(w.owner) + w.bal(w.renter) + w.platform_bal(), 5_000_000)

    def test_payment_failure_then_retry(self):
        w = self.w
        poor = w.student("پویا", "09123000000", "9731099")
        r = w.approved(renter=poor)
        with self.assertRaises(PaymentFailedError):
            self.p.pay(poor.id, r.id)
        self.assertEqual(self.p.get_rental(poor.id, r.id).status, S.AWAITING_PAYMENT)
        self.assertTrue(w.notifier.of_kind(poor.id, NotificationKind.PAYMENT_FAILED))
        w.fund(poor, 2_000_000)
        self.assertEqual(self.p.pay(poor.id, r.id).status, S.ACTIVE)
        self.assertEqual(w.bal(poor), 400_000)  # 2,000,000 - (600,000 + 1,000,000)
        with self.p.ctx.uow_factory() as uow:
            pays = uow.payments.list_for_rental(r.id)
        self.assertEqual(sorted((p.type.value, p.status.value) for p in pays),
                         [("deposit", "failed"), ("deposit", "paid"),
                          ("rent", "failed"), ("rent", "paid")])

    def test_owner_rejects(self):
        r = self.w.request()
        r = self.p.decide_request(self.w.owner.id, r.id, False, reason="لازمش دارم")
        self.assertEqual(r.status, S.REJECTED)
        self.assertTrue(self.w.notifier.of_kind(self.w.renter.id, NotificationKind.REQUEST_REJECTED))
        with self.assertRaises(InvalidStateError):
            self.p.pay(self.w.renter.id, r.id)

    def test_cannot_pay_twice_or_skip_steps(self):
        w = self.w
        r = w.active()
        with self.assertRaises(InvalidStateError):
            self.p.pay(w.renter.id, r.id)
        with self.assertRaises(InvalidStateError):  # return before handover
            self.p.return_item(w.renter.id, r.id, w.sp.id)
        with self.assertRaises(InvalidStateError):  # inspect before return
            self.p.inspect_return(w.owner.id, r.id, intact=True, care_score=5)
        with self.assertRaises(InvalidStateError):  # request not yet decided
            r2 = w.request()
            self.p.pay(w.renter.id, r2.id)

    def test_only_right_party_can_act(self):
        w = self.w
        r = w.request()
        with self.assertRaises(PermissionDeniedError):
            self.p.decide_request(w.renter.id, r.id, True, safe_point_id=w.sp.id)
        r = self.p.decide_request(w.owner.id, r.id, True, safe_point_id=w.sp.id)
        with self.assertRaises(PermissionDeniedError):
            self.p.pay(w.owner.id, r.id)
        stranger = w.student("غریبه", "09123111111", "9731100")
        with self.assertRaises(PermissionDeniedError):
            self.p.get_rental(stranger.id, r.id)

    def test_request_validation(self):
        w = self.w
        with self.assertRaises(ValidationError):  # own item
            self.p.request_rental(w.owner.id, w.suitcase.id, w.start, w.start + timedelta(days=1))
        with self.assertRaises(ValidationError):  # end <= start
            self.p.request_rental(w.renter.id, w.suitcase.id, w.start, w.start)
        with self.assertRaises(ValidationError):  # in the past
            self.p.request_rental(w.renter.id, w.suitcase.id, w.start - timedelta(days=5),
                                  w.start - timedelta(days=2))
        self.p.set_item_listed(w.owner.id, w.suitcase.id, False)
        with self.assertRaises(ValidationError):  # unlisted
            w.request()

    def test_overlapping_booking_is_blocked_after_approval(self):
        w = self.w
        first = w.approved()                       # blocks the period
        other = w.student("نیلوفر", "09123222222", "9731101")
        r2 = w.request(renter=other)
        with self.assertRaises(DateConflictError):
            self.p.decide_request(w.owner.id, r2.id, True, safe_point_id=w.sp.id)
        # non-overlapping period is fine
        r3 = self.p.request_rental(other.id, w.suitcase.id, w.start + timedelta(days=3),
                                   w.start + timedelta(days=5))
        self.assertEqual(self.p.decide_request(w.owner.id, r3.id, True,
                                               safe_point_id=w.sp.id).status, S.AWAITING_PAYMENT)
        # after the first one is cancelled the period is free again
        self.p.cancel_rental(w.renter.id, first.id)
        self.assertEqual(self.p.decide_request(w.owner.id, r2.id, True,
                                               safe_point_id=w.sp.id).status, S.AWAITING_PAYMENT)

    def test_free_lending_without_deposit(self):
        w = self.w
        free = self.p.add_item(w.owner.id, "کتاب", 0, 0, 500_000)
        r = self.p.request_rental(w.renter.id, free.id, w.start, w.start + timedelta(days=7))
        self.p.decide_request(w.owner.id, r.id, True, safe_point_id=w.sp.id)
        self.p.pay(w.renter.id, r.id)
        self.p.handover(w.owner.id, r.id, w.sp.id, ["b.jpg"])
        self.p.return_item(w.renter.id, r.id, w.sp.id)
        r = self.p.inspect_return(w.owner.id, r.id, intact=True, care_score=4)
        self.assertEqual(r.status, S.SETTLED)
        self.assertEqual(w.bal(w.renter), 5_000_000)  # nothing charged

    def test_ledger_rows_after_settlement(self):
        w = self.w
        r = w.settled()
        with self.p.ctx.uow_factory() as uow:
            rows = {(p.type, p.user_id): p.amount for p in uow.payments.list_for_rental(r.id)
                    if p.status is PaymentStatus.PAID}
        self.assertEqual(rows[(PaymentType.RENT, w.renter.id)], 600_000)
        self.assertEqual(rows[(PaymentType.DEPOSIT, w.renter.id)], 1_000_000)
        self.assertEqual(rows[(PaymentType.PAYOUT, w.owner.id)], 540_000)
        self.assertEqual(rows[(PaymentType.REFUND, w.renter.id)], 1_000_000)
        self.assertEqual(rows[(PaymentType.FEE, None)], 60_000)
