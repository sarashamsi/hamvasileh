from hamvasileh.exceptions import SafePointError, ValidationError
from tests.helpers import WorldTestCase


class SafePointTests(WorldTestCase):
    def test_approval_requires_safe_point(self):
        r = self.w.request()
        with self.assertRaises(SafePointError):
            self.p.decide_request(self.w.owner.id, r.id, True)

    def test_safe_point_must_belong_to_both_universities(self):
        r = self.w.request()
        with self.assertRaises(SafePointError):
            self.p.decide_request(self.w.owner.id, r.id, True, safe_point_id=self.w.sp_uni2.id)

    def test_cross_university_request_cannot_be_approved(self):
        outsider = self.w.student("بیرونی", "09123444444", "8800001", uni=self.w.uni2)
        r = self.w.request(renter=outsider)
        for sp in (self.w.sp, self.w.sp_uni2):
            with self.assertRaises(SafePointError):
                self.p.decide_request(self.w.owner.id, r.id, True, safe_point_id=sp.id)

    def test_handover_and_return_only_at_agreed_point(self):
        w = self.w
        r = w.active()
        with self.assertRaises(SafePointError):
            self.p.handover(w.owner.id, r.id, w.sp_other.id, ["a.jpg"])
        self.p.handover(w.owner.id, r.id, w.sp.id, ["a.jpg"])
        with self.assertRaises(SafePointError):
            self.p.return_item(w.renter.id, r.id, w.sp_other.id)

    def test_handover_requires_photos(self):
        r = self.w.active()
        with self.assertRaises(ValidationError):
            self.p.handover(self.w.owner.id, r.id, self.w.sp.id, [])
