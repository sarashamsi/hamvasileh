from datetime import timedelta

from hamvasileh.domain.enums import NotificationKind, RentalStatus
from hamvasileh.exceptions import (InvalidStateError, NotFoundError, PermissionDeniedError,
                                   PlatformError, ValidationError)
from hamvasileh.repositories.memory import InMemoryDatabase, InMemoryUnitOfWork
from hamvasileh.domain.models import University
from tests.helpers import WorldTestCase

S = RentalStatus


class ReviewTests(WorldTestCase):
    def test_rating_only_after_settlement(self):
        w = self.w
        r = w.returned()
        with self.assertRaises(InvalidStateError):
            self.p.rate(w.renter.id, r.id, 5)

    def test_one_review_per_party_and_completion(self):
        w = self.w
        r = w.settled()
        self.assertEqual(self.p.rate(w.renter.id, r.id, 5, "عالی").status, S.SETTLED)
        with self.assertRaises(ValidationError):
            self.p.rate(w.renter.id, r.id, 4)                       # second review by same user
        self.assertEqual(self.p.rate(w.owner.id, r.id, 4).status, S.COMPLETED)
        with self.assertRaises(ValidationError):
            self.p.rate(w.owner.id, r.id, 4)                        # already rated

    def test_rating_validation_and_permissions(self):
        w = self.w
        r = w.settled()
        for bad in (0, 6, True, 3.5):
            with self.assertRaises(ValidationError):
                self.p.rate(w.renter.id, r.id, bad)
        stranger = w.student("غریبه", "09123111111", "9731100")
        with self.assertRaises(PermissionDeniedError):
            self.p.rate(stranger.id, r.id, 5)

    def test_profile_shows_rating_average_without_private_data(self):
        w = self.w
        r = w.settled()
        self.p.rate(w.owner.id, r.id, 4)
        prof = self.p.renter_profile_for_owner(w.owner.id, r.id)
        self.assertEqual((prof.name, prof.level, prof.rating_avg, prof.rating_count),
                         ("سارا", 2, 4.0, 1))
        self.assertFalse(hasattr(prof, "mobile") or hasattr(prof, "student_no"))
        self.assertEqual(self.p.public_profile(w.renter.id, w.owner.id).name, "علی")

    def test_renter_profile_only_for_item_owner(self):
        r = self.w.request()
        with self.assertRaises(PermissionDeniedError):
            self.p.renter_profile_for_owner(self.w.renter.id, r.id)


class CancelAndExpiryTests(WorldTestCase):
    def test_cancel_before_payment_moves_no_money(self):
        w = self.w
        r = w.approved()
        r = self.p.cancel_rental(w.renter.id, r.id, "منصرف شدم")
        self.assertEqual(r.status, S.CANCELLED)
        self.assertEqual(w.bal(w.renter), 5_000_000)

    def test_cancel_when_active_refunds_everything(self):
        w = self.w
        r = w.active()
        self.assertEqual(w.bal(w.renter), 5_000_000 - 1_600_000)
        r = self.p.cancel_rental(w.owner.id, r.id, "وسیله خراب شد")
        self.assertEqual(r.status, S.CANCELLED)
        self.assertEqual(w.bal(w.renter), 5_000_000)
        self.assertEqual(w.gateway.escrows, {})
        self.assertTrue(w.notifier.of_kind(w.renter.id, NotificationKind.CANCELLED))

    def test_cannot_cancel_after_handover_or_by_stranger(self):
        w = self.w
        r = w.in_rental()
        with self.assertRaises(InvalidStateError):
            self.p.cancel_rental(w.renter.id, r.id)
        stranger = w.student("غریبه", "09123111111", "9731100")
        with self.assertRaises(PermissionDeniedError):
            self.p.cancel_rental(stranger.id, r.id)

    def test_unanswered_request_expires(self):
        w = self.w
        r = w.request()
        w.clock.advance(hours=47)
        self.assertEqual(self.p.expire_overdue(), [])
        w.clock.advance(hours=2)
        self.assertEqual(self.p.expire_overdue(), [r.id])
        self.assertEqual(self.p.get_rental(w.renter.id, r.id).status, S.EXPIRED)
        with self.assertRaises(InvalidStateError):
            self.p.decide_request(w.owner.id, r.id, True, safe_point_id=w.sp.id)

    def test_stale_request_cannot_be_approved_even_without_sweep(self):
        w = self.w
        r = w.request()
        w.clock.advance(hours=49)
        with self.assertRaises(InvalidStateError):
            self.p.decide_request(w.owner.id, r.id, True, safe_point_id=w.sp.id)
        self.assertEqual(self.p.get_rental(w.owner.id, r.id).status, S.EXPIRED)

    def test_unpaid_approval_lapses_and_cannot_be_paid(self):
        w = self.w
        r = w.approved()
        w.clock.advance(hours=25)
        with self.assertRaises(InvalidStateError):
            self.p.pay(w.renter.id, r.id)
        self.assertEqual(self.p.get_rental(w.renter.id, r.id).status, S.CANCELLED)
        self.assertEqual(w.bal(w.renter), 5_000_000)


class PersistenceLayerTests(WorldTestCase):
    def test_unit_of_work_rolls_back_on_error(self):
        db = InMemoryDatabase()
        with self.assertRaises(RuntimeError):
            with InMemoryUnitOfWork(db) as uow:
                uow.universities.add(University(name="X"))
                raise RuntimeError("boom")
        with InMemoryUnitOfWork(db) as uow:
            self.assertIsNone(uow.universities.get(1))
            self.assertEqual(uow.universities.add(University(name="Y")).id, 1)  # counter rolled back

    def test_repositories_return_copies_and_need_explicit_update(self):
        db = InMemoryDatabase()
        with InMemoryUnitOfWork(db) as uow:
            uni = uow.universities.add(University(name="A"))
            uni.name = "mutated-without-update"
        with InMemoryUnitOfWork(db) as uow:
            self.assertEqual(uow.universities.get(uni.id).name, "A")
            fresh = uow.universities.get(uni.id)
            fresh.name = "B"
            uow.universities.update(fresh)
        with InMemoryUnitOfWork(db) as uow:
            self.assertEqual(uow.universities.get(uni.id).name, "B")
            with self.assertRaises(NotFoundError):
                uow.universities.update(University(name="ghost", id=99))

    def test_item_validation(self):
        w = self.w
        for kwargs in (dict(title=" ", daily_price=1, deposit_amount=0, value=10),
                       dict(title="a", daily_price=-1, deposit_amount=0, value=10),
                       dict(title="a", daily_price=1, deposit_amount=11, value=10),
                       dict(title="a", daily_price=1, deposit_amount=0, value=0),
                       dict(title="a", daily_price=1.5, deposit_amount=0, value=10)):
            with self.assertRaises(ValidationError):
                self.p.add_item(w.owner.id, **kwargs)
        with self.assertRaises(PermissionDeniedError):
            self.p.set_item_listed(w.renter.id, w.suitcase.id, False)

    def test_all_domain_errors_share_one_base(self):
        with self.assertRaises(PlatformError):
            self.p.login("09129999999")
