from datetime import datetime, timedelta
import os
import unittest

from hamvasileh import build_platform
from hamvasileh.clock import FixedClock
from hamvasileh.integrations.interfaces import PLATFORM_ACCOUNT, user_account
from hamvasileh.integrations.mocks import MockNotifier, MockPaymentGateway, MockUniversityVerifier


def storage_factory():
    """``HAMVASILEH_BACKEND=sqlite python -m unittest`` runs the whole suite on
    the SQLite backend; the default is the in-memory one."""
    if os.environ.get("HAMVASILEH_BACKEND", "memory").lower() == "sqlite":
        from hamvasileh.repositories.sqlite import sqlite_uow_factory
        return sqlite_uow_factory(":memory:")
    return None


class World:
    """Fresh in-memory platform with an admin, 2 universities, owner and renter."""

    def __init__(self, settings=None):
        self.clock = FixedClock(datetime(2026, 11, 14, 10, 0))
        self.verifier = MockUniversityVerifier()
        self.gateway = MockPaymentGateway()
        self.notifier = MockNotifier()
        self.p = build_platform(settings=settings, clock=self.clock, verifier=self.verifier,
                                gateway=self.gateway, notifier=self.notifier,
                                uow_factory=storage_factory())
        self.admin = self.p.bootstrap_admin("مدیر", "09100000000")
        self.uni = self.p.register_university(self.admin.id, "امیرکبیر", "aut.ac.ir", "تهران")
        self.uni2 = self.p.register_university(self.admin.id, "شریف", "sharif.edu", "تهران")
        self.sp = self.p.add_safe_point(self.admin.id, self.uni.id, "لابی خوابگاه")
        self.sp_other = self.p.add_safe_point(self.admin.id, self.uni.id, "نگهبانی")
        self.sp_uni2 = self.p.add_safe_point(self.admin.id, self.uni2.id, "لابی شریف")
        self.start = self.clock.today() + timedelta(days=1)
        self.owner = self.student("علی", "09121111111", "9731001")
        self.renter = self.student("سارا", "09122222222", "9731002")
        self.fund(self.renter, 5_000_000)
        self.suitcase = self.p.add_item(self.owner.id, "چمدان", 200_000, 1_000_000, 3_000_000,
                                        images=["s.jpg"])
        self.drill = self.p.add_item(self.owner.id, "دریل", 300_000, 3_000_000, 12_000_000)

    # -- builders -------------------------------------------------------
    def student(self, name, mobile, student_no, uni=None):
        uni = uni or self.uni
        self.verifier.register_student(uni.id, student_no, mobile)
        return self.p.sign_up_flow(name, mobile, student_no, uni.id)

    def fund(self, user, amount):
        self.gateway.top_up(user_account(user.id), amount)

    def bal(self, user):
        return self.gateway.balance(user_account(user.id))

    def platform_bal(self):
        return self.gateway.balance(PLATFORM_ACCOUNT)

    def request(self, item=None, renter=None, days=3):
        return self.p.request_rental((renter or self.renter).id, (item or self.suitcase).id,
                                     self.start, self.start + timedelta(days=days))

    def approved(self, **kw):
        r = self.request(**kw)
        return self.p.decide_request(self.owner.id, r.id, True, safe_point_id=self.sp.id)

    def active(self, **kw):
        r = self.approved(**kw)
        return self.p.pay(r.renter_id, r.id)

    def in_rental(self, **kw):
        r = self.active(**kw)
        return self.p.handover(self.owner.id, r.id, self.sp.id, ["before.jpg"])

    def returned(self, **kw):
        r = self.in_rental(**kw)
        return self.p.return_item(r.renter_id, r.id, self.sp.id, ["after.jpg"])

    def settled(self, care=5, **kw):
        r = self.returned(**kw)
        return self.p.inspect_return(self.owner.id, r.id, intact=True, care_score=care)

    def under_review(self, claimed=400_000, **kw):
        r = self.returned(**kw)
        return self.p.inspect_return(self.owner.id, r.id, intact=False, claimed_amount=claimed,
                                     evidence=["dmg.jpg"], notes="خسارت")


class WorldTestCase(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.p = self.w.p
