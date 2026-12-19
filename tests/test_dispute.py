from hamvasileh.domain.enums import ClaimStatus, RentalStatus
from hamvasileh.exceptions import InvalidStateError, PermissionDeniedError, ValidationError
from tests.helpers import WorldTestCase

S = RentalStatus


class DisputeTests(WorldTestCase):
    def test_damage_report_requires_evidence_and_valid_amount(self):
        w = self.w
        r = w.returned()
        with self.assertRaises(ValidationError):   # no evidence
            self.p.inspect_return(w.owner.id, r.id, intact=False, claimed_amount=100_000)
        with self.assertRaises(ValidationError):   # above deposit (1,000,000)
            self.p.inspect_return(w.owner.id, r.id, intact=False, claimed_amount=1_000_001,
                                  evidence=["x.jpg"])
        for bad in (0, -5, None):
            with self.assertRaises(ValidationError):
                self.p.inspect_return(w.owner.id, r.id, intact=False, claimed_amount=bad,
                                      evidence=["x.jpg"])
        self.assertEqual(self.p.get_rental(w.owner.id, r.id).status, S.RETURNED)  # unchanged

    def test_approved_damage_money_and_trust(self):
        w = self.w
        w.settled(care=5)                          # renter: level 2
        before_o, before_r, before_p = w.bal(w.owner), w.bal(w.renter), w.platform_bal()
        r = w.under_review(claimed=400_000)
        self.assertEqual(r.status, S.UNDER_REVIEW)
        r = self.p.admin_resolve(w.admin.id, r.id, approved=True, approved_amount=300_000)
        self.assertEqual(r.status, S.SETTLED)
        self.assertEqual(w.bal(w.owner) - before_o, 540_000 + 300_000)
        self.assertEqual(w.bal(w.renter) - before_r, -(600_000 + 300_000))   # 700,000 deposit back
        self.assertEqual(w.platform_bal() - before_p, 60_000)
        self.assertEqual(w.gateway.escrows, {})
        s = self.p.trust_summary(w.renter.id)
        self.assertEqual((s.level, s.points, s.good_rentals), (1, 0, 0))

    def test_rejected_claim_releases_full_deposit_without_trust_change(self):
        w = self.w
        w.settled(care=5)
        before = self.p.trust_summary(w.renter.id)
        before_r = w.bal(w.renter)
        r = w.under_review(claimed=400_000)
        r = self.p.admin_resolve(w.admin.id, r.id, approved=False, note="مدرک کافی نیست")
        self.assertEqual(r.status, S.SETTLED)
        self.assertEqual(w.bal(w.renter) - before_r, -600_000)   # only the rent is spent
        self.assertEqual(self.p.trust_summary(w.renter.id), before)
        with self.p.ctx.uow_factory() as uow:
            claim = uow.claims.get_by_rental(r.id)
        self.assertEqual((claim.status, claim.approved_amount), (ClaimStatus.REJECTED, 0))

    def test_only_admin_resolves_and_only_once(self):
        w = self.w
        r = w.under_review()
        with self.assertRaises(PermissionDeniedError):
            self.p.admin_resolve(w.owner.id, r.id, approved=True, approved_amount=100_000)
        self.p.admin_resolve(w.admin.id, r.id, approved=False)
        with self.assertRaises(InvalidStateError):
            self.p.admin_resolve(w.admin.id, r.id, approved=False)

    def test_approved_amount_cannot_exceed_claim(self):
        w = self.w
        r = w.under_review(claimed=400_000)
        with self.assertRaises(ValidationError):
            self.p.admin_resolve(w.admin.id, r.id, approved=True, approved_amount=500_000)
        with self.assertRaises(ValidationError):
            self.p.admin_resolve(w.admin.id, r.id, approved=True, approved_amount=0)
        self.assertEqual(self.p.get_rental(w.admin.id, r.id).status, S.UNDER_REVIEW)  # rolled back

    def test_failed_resolution_leaves_no_partial_state(self):
        w = self.w
        r = w.under_review(claimed=400_000)
        try:
            self.p.admin_resolve(w.admin.id, r.id, approved=True, approved_amount=999_999_999)
        except ValidationError:
            pass
        with self.p.ctx.uow_factory() as uow:
            self.assertEqual(uow.claims.get_by_rental(r.id).status, ClaimStatus.PENDING)
        self.assertIn(r.escrow_ref, w.gateway.escrows)   # escrow untouched
