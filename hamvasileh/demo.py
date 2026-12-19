"""Runnable walkthrough of the five scenarios of report section 8-5.

    python -m hamvasileh
"""
from datetime import datetime, timedelta

from .clock import FixedClock
from .container import build_platform
from .exceptions import PaymentFailedError, PlatformError, SafePointError, TrustLevelError
from .integrations.interfaces import PLATFORM_ACCOUNT, user_account
from .integrations.mocks import MockNotifier, MockPaymentGateway, MockUniversityVerifier


def _h(title: str) -> None:
    print(f"\n{'=' * 64}\n{title}\n{'=' * 64}")


def _money(n: int) -> str:
    return f"{n:,} ریال"


class DemoWorld:
    def __init__(self) -> None:
        self.clock = FixedClock(datetime(2026, 11, 14, 10, 0))
        self.verifier = MockUniversityVerifier()
        self.gateway = MockPaymentGateway()
        self.notifier = MockNotifier()
        self.p = build_platform(clock=self.clock, verifier=self.verifier,
                                gateway=self.gateway, notifier=self.notifier)
        self.admin = self.p.bootstrap_admin("مدیر سیستم", "09100000000")
        self.uni = self.p.register_university(self.admin.id, "دانشگاه صنعتی امیرکبیر", "aut.ac.ir", "تهران")
        self.lobby = self.p.add_safe_point(self.admin.id, self.uni.id, "لابی خوابگاه")
        self.start = self.clock.today() + timedelta(days=1)

    def student(self, name: str, mobile: str, student_no: str):
        self.verifier.register_student(self.uni.id, student_no, mobile)
        return self.p.sign_up_flow(name, mobile, student_no, self.uni.id)

    def balance(self, user) -> int:
        return self.gateway.balance(user_account(user.id))

    def full_cycle(self, renter, owner, item, care_score=5, days=3):
        p = self.p
        r = p.request_rental(renter.id, item.id, self.start, self.start + timedelta(days=days))
        p.decide_request(owner.id, r.id, True, safe_point_id=self.lobby.id)
        p.pay(renter.id, r.id)
        p.handover(owner.id, r.id, self.lobby.id, ["before.jpg"])
        p.return_item(renter.id, r.id, self.lobby.id, ["after.jpg"])
        return p.inspect_return(owner.id, r.id, intact=True, care_score=care_score)


def run_demo() -> None:
    w = DemoWorld()
    p = w.p
    owner = w.student("علی (مالک)", "09121111111", "9731001")
    sara = w.student("سارا (مستأجر)", "09122222222", "9731002")
    w.gateway.top_up(user_account(sara.id), 5_000_000)
    suitcase = p.add_item(owner.id, "چمدان", daily_price=200_000, deposit_amount=1_000_000,
                          value=3_000_000, images=["suitcase.jpg"])
    drill = p.add_item(owner.id, "دریل", daily_price=300_000, deposit_amount=3_000_000,
                       value=12_000_000, images=["drill.jpg"])

    _h("سناریو ۱: مسیر موفق (چمدان، ۳ روز، نمره مراقبت ۵)")
    print("سطح سارا قبل:", p.trust_summary(sara.id).level)
    w.full_cycle(sara, owner, suitcase, care_score=5)
    print("مالک (پس از کسر کارمزد):", _money(w.balance(owner)))
    print("کارمزد پلتفرم:", _money(w.gateway.balance(PLATFORM_ACCOUNT)))
    print("موجودی سارا:", _money(w.balance(sara)))
    t = p.trust_summary(sara.id)
    print(f"سطح سارا بعد: {t.level} «{t.level_name}» (امتیاز {t.points}، اجاره خوب {t.good_rentals})")

    _h("سناریو ۲: سقف سطح")
    newbie = w.student("نوید (تازه‌وارد)", "09123333333", "9731003")
    try:
        p.request_rental(newbie.id, drill.id, w.start, w.start + timedelta(days=2))
    except TrustLevelError as e:
        print("سطح ۱ ← رد شد:", e)
    r = p.request_rental(sara.id, drill.id, w.start, w.start + timedelta(days=2))
    print("سطح ۲ ← درخواست دریل ثبت شد، وضعیت:", r.status.label_fa)
    p.decide_request(owner.id, r.id, False, reason="فعلاً لازمش دارم")

    _h("سناریو ۳: نقطه امن")
    r = p.request_rental(sara.id, suitcase.id, w.start, w.start + timedelta(days=1))
    try:
        p.decide_request(owner.id, r.id, True)
    except SafePointError as e:
        print("تأیید بدون نقطه امن ← رد شد:", e)
    p.decide_request(owner.id, r.id, True, safe_point_id=w.lobby.id)
    p.pay(sara.id, r.id)
    other = p.add_safe_point(w.admin.id, w.uni.id, "نگهبانی دانشکده")
    try:
        p.handover(owner.id, r.id, other.id, ["x.jpg"])
    except SafePointError as e:
        print("تحویل در نقطه دیگر ← رد شد:", e)
    p.cancel_rental(sara.id, r.id, "منصرف شدم")
    print("لغو پیش از تحویل: ودیعه و اجاره کامل برگشت، وضعیت:", p.get_rental(sara.id, r.id).status.label_fa)

    _h("سناریو ۴: خسارت و داوری")
    bal_o, bal_s = w.balance(owner), w.balance(sara)
    r = p.request_rental(sara.id, suitcase.id, w.start, w.start + timedelta(days=3))
    p.decide_request(owner.id, r.id, True, safe_point_id=w.lobby.id)
    p.pay(sara.id, r.id)
    p.handover(owner.id, r.id, w.lobby.id, ["before.jpg"])
    p.return_item(sara.id, r.id, w.lobby.id, ["after.jpg"])
    p.inspect_return(owner.id, r.id, intact=False, claimed_amount=400_000,
                     evidence=["scratch.jpg"], notes="خط و خش عمیق")
    p.admin_resolve(w.admin.id, r.id, approved=True, approved_amount=300_000, note="تأیید جزئی")
    print("افزایش موجودی مالک (اجاره پس از کارمزد + خسارت):", _money(w.balance(owner) - bal_o))
    print("تغییر موجودی سارا (اجاره + خسارت):", _money(w.balance(sara) - bal_s))
    t = p.trust_summary(sara.id)
    print(f"سطح سارا: {t.level} «{t.level_name}» (امتیاز {t.points}، اجاره خوب {t.good_rentals})")

    _h("سناریو ۵: پرداخت ناموفق و تلاش دوباره")
    poor = w.student("پویا (بدون موجودی)", "09124444444", "9731004")
    r = p.request_rental(poor.id, suitcase.id, w.start, w.start + timedelta(days=2))
    p.decide_request(owner.id, r.id, True, safe_point_id=w.lobby.id)
    try:
        p.pay(poor.id, r.id)
    except PaymentFailedError as e:
        print("موجودی ناکافی ← رد شد:", e)
    w.gateway.top_up(user_account(poor.id), 2_000_000)
    p.pay(poor.id, r.id)
    print("پس از شارژ، پرداخت موفق بود؛ وضعیت:", p.get_rental(poor.id, r.id).status.label_fa)

    _h("اعلان‌های ارسال‌شده به سارا")
    for n in w.notifier.sent:
        if n.user_id == sara.id:
            print(f"- [{n.kind.value}] {n.message}")


if __name__ == "__main__":
    try:
        run_demo()
    except PlatformError as exc:  # pragma: no cover
        print("خطا:", exc)
