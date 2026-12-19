from datetime import timedelta

from hamvasileh.domain.enums import VerificationStatus
from hamvasileh.exceptions import (DuplicateError, NotFoundError, NotVerifiedError,
                                   PermissionDeniedError, ValidationError)
from tests.helpers import WorldTestCase


class IdentityTests(WorldTestCase):
    def test_fake_user_is_rejected(self):
        with self.assertRaises(NotVerifiedError):
            self.p.sign_up_flow("جعلی", "09125555555", "0000000", self.w.uni.id)  # not in registry
        user = self.p.login("09125555555")
        self.assertIs(user.verification_status, VerificationStatus.REJECTED)

    def test_unverified_user_cannot_operate(self):
        ghost = self.p.register("روح", "09126666666", "1111111", self.w.uni.id)  # PENDING
        with self.assertRaises(NotVerifiedError):
            self.p.add_item(ghost.id, "کتاب", 1000, 0, 100_000)
        with self.assertRaises(NotVerifiedError):
            self.p.search_items(ghost.id)
        with self.assertRaises(NotVerifiedError):
            self.p.request_rental(ghost.id, self.w.suitcase.id, self.w.start,
                                  self.w.start + timedelta(days=1))

    def test_verification_can_be_retried_after_university_record_appears(self):
        user = self.p.register("دیرتأیید", "09127777777", "2222222", self.w.uni.id)
        self.assertFalse(self.p.verify_identity(user.id))
        self.w.verifier.register_student(self.w.uni.id, "2222222", "09127777777")
        self.assertTrue(self.p.verify_identity(user.id))

    def test_duplicates_and_validation(self):
        with self.assertRaises(DuplicateError):
            self.p.register("x", "09121111111", "5555555", self.w.uni.id)
        with self.assertRaises(DuplicateError):
            self.p.register("x", "09128888888", "9731001", self.w.uni.id)
        with self.assertRaises(ValidationError):
            self.p.register("x", "12345", "5555556", self.w.uni.id)
        with self.assertRaises(ValidationError):
            self.p.register("  ", "09128888888", "5555556", self.w.uni.id)
        with self.assertRaises(NotFoundError):
            self.p.register("x", "09128888888", "5555556", 999)

    def test_login(self):
        self.assertEqual(self.p.login("09121111111").id, self.w.owner.id)
        with self.assertRaises(NotFoundError):
            self.p.login("09129999999")

    def test_only_admin_can_administer(self):
        with self.assertRaises(PermissionDeniedError):
            self.p.add_safe_point(self.w.owner.id, self.w.uni.id, "جعلی")
        with self.assertRaises(PermissionDeniedError):
            self.p.register_university(self.w.owner.id, "دانشگاه جعلی")
