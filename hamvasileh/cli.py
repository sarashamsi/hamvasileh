"""Command-line tools on a seeded in-memory platform.

    python -m hamvasileh.cli demo                 # the 5 report scenarios
    python -m hamvasileh.cli seed --report        # sample data + admin dashboard
    python -m hamvasileh.cli search دریل --sort price_asc
    python -m hamvasileh.cli export rentals       # CSV to stdout
    python -m hamvasileh.cli states               # rental state machine
    python -m hamvasileh.cli jalali 2026-11-14
    python -m hamvasileh.cli serve --db data.db --seed  # REST API on :8000
    python -m hamvasileh.cli db info data.db      # tables / row counts
    python -m hamvasileh.cli db backup data.db copy.db
    python -m hamvasileh.cli price 4500000 --condition like_new
    python -m hamvasileh.cli badges               # badge catalog
    python -m hamvasileh.cli routes               # API route list
"""
import argparse
import sys
from datetime import date, datetime, timedelta
from typing import List, Optional

from .clock import FixedClock
from .container import build_platform
from .domain.enums import SortOrder
from .domain.state_machine import describe_transitions
from .integrations.interfaces import user_account
from .integrations.mocks import MockNotifier, MockPaymentGateway, MockUniversityVerifier
from .services.search import SearchFilters
from .utils import fmt_jalali, fmt_rial, parse_jalali

SAMPLE_STUDENTS = (
    ("سارا احمدی", "09121110001", "4031001"),
    ("علی رضایی", "09121110002", "4031002"),
    ("نگار موسوی", "09121110003", "4031003"),
    ("محمد کریمی", "09121110004", "4031004"),
)
SAMPLE_ITEMS = (
    (0, "ماشین حساب مهندسی", 80_000, 300_000, 2_500_000),
    (1, "دریل شارژی", 150_000, 700_000, 4_500_000),
    (2, "کتاب ساختمان داده", 0, 100_000, 500_000),
    (3, "چادر دو نفره", 120_000, 500_000, 3_000_000),
    (1, "جعبه ابزار", 50_000, 200_000, 1_200_000),
)


class SeededWorld:
    """A small but complete world: admin, university, students, items and a
    few rentals in different states."""

    def __init__(self, db_path: Optional[str] = None, clock=None) -> None:
        self.clock = clock or FixedClock(datetime(2026, 11, 14, 10, 0))
        self.verifier = MockUniversityVerifier()
        self.gateway = MockPaymentGateway()
        self.notifier = MockNotifier()
        self.p = build_platform(clock=self.clock, verifier=self.verifier,
                                gateway=self.gateway, notifier=self.notifier,
                                db_path=db_path)
        p = self.p
        self.admin = p.bootstrap_admin("مدیر", "09100000000")
        self.uni = p.register_university(self.admin.id, "دانشگاه نمونه", "example.edu", "تهران")
        self.sp = p.add_safe_point(self.admin.id, self.uni.id, "کتابخانه مرکزی")
        self.users = []
        for name, mobile, sno in SAMPLE_STUDENTS:
            self.verifier.register_student(self.uni.id, sno, mobile)
            u = p.sign_up_flow(name, mobile, sno, self.uni.id)
            self.gateway.top_up(user_account(u.id), 10_000_000)
            self.users.append(u)
        self.items = [p.add_item(self.users[o].id, t, d, dep, v) for o, t, d, dep, v in SAMPLE_ITEMS]
        self._seed_rentals()

    def _seed_rentals(self) -> None:
        p, start = self.p, self.clock.today() + timedelta(days=1)
        for renter, item in ((0, 1), (2, 3), (3, 0)):
            r = p.request_rental(self.users[renter].id, self.items[item].id, start,
                                 start + timedelta(days=3))
            owner = self.items[item].owner_id
            r = p.decide_request(owner, r.id, True, safe_point_id=self.sp.id)
            r = p.pay(r.renter_id, r.id)
            r = p.handover(owner, r.id, self.sp.id, ["before.jpg"])
            r = p.return_item(r.renter_id, r.id, self.sp.id, ["after.jpg"])
            p.inspect_return(owner, r.id, intact=True, care_score=5)
        p.request_rental(self.users[1].id, self.items[3].id, start + timedelta(days=10),
                         start + timedelta(days=12))


def _print_dashboard(world: SeededWorld) -> None:
    d = world.p.dashboard(world.admin.id)
    print(f"کاربران: {d.users} | وسایل: {d.items} | اجاره‌ها: {d.rentals}")
    print(f"وضعیت‌ها: {d.by_status}")
    print(f"حجم اجاره: {fmt_rial(d.gross_rent)} | کارمزد: {fmt_rial(d.platform_fees)}")
    print(f"نرخ تکمیل: {d.completion_rate}% | نرخ اختلاف: {d.dispute_rate}%")
    for title, n in d.top_items:
        print(f"  • {title}: {n}")


def cmd_demo(_args) -> int:
    from .demo import run_demo
    run_demo()
    return 0


def cmd_seed(args) -> int:
    world = SeededWorld()
    print(f"{len(world.users)} دانشجو، {len(world.items)} وسیله ساخته شد.")
    if args.report:
        _print_dashboard(world)
    return 0


def cmd_search(args) -> int:
    world = SeededWorld()
    page = world.p.advanced_search(world.users[0].id, SearchFilters(
        query=args.query or "", sort=SortOrder(args.sort), max_price=args.max_price,
        free_only=args.free, page=args.page))
    for listing in page.items:
        it = listing.item
        print(f"#{it.id} {it.title} — {fmt_rial(it.daily_price)}/روز — مالک: {listing.owner_name}")
    print(f"صفحه {page.page} از {page.pages} ({page.total} نتیجه)")
    return 0


def cmd_export(args) -> int:
    world = SeededWorld()
    fn = world.p.export_rentals_csv if args.what == "rentals" else world.p.export_payments_csv
    sys.stdout.write(fn(world.admin.id))
    return 0


def cmd_states(_args) -> int:
    print("\n".join(describe_transitions()))
    return 0


def cmd_jalali(args) -> int:
    text = args.date
    if "/" in text or text.startswith(("13", "14", "۱۳", "۱۴")):
        d = parse_jalali(text)
        print(d.isoformat())
    else:
        d = date.fromisoformat(text)
        print(fmt_jalali(d), "—", fmt_jalali(d, long=True))
    return 0


def cmd_serve(args) -> int:
    """REST API. With --seed a demo world is created (students log in with
    their mobile number, e.g. 09121110001; admin: 09100000000)."""
    from .api import ApiApp
    from .api.server import serve
    from .clock import SystemClock
    if args.seed:
        world = SeededWorld(db_path=args.db, clock=SystemClock())
        platform = world.p
        print("دادهٔ نمونه ساخته شد؛ ورود با موبایل 09121110001 (مدیر: 09100000000).")
    else:
        platform = build_platform(db_path=args.db)
    serve(ApiApp(platform), args.host, args.port)
    return 0


def cmd_db(args) -> int:
    from .repositories.sqlite import SqliteDatabase
    db = SqliteDatabase(args.path)
    try:
        if args.action == "info":
            print(f"schema_version: {db.get_meta('schema_version')}")
            print(f"integrity: {'ok' if db.integrity_ok() else 'BROKEN'}")
            for table, n in db.row_counts().items():
                print(f"  {table}: {n}")
        elif args.action == "backup":
            if not args.target:
                print("مسیر مقصد پشتیبان را بدهید.", file=sys.stderr)
                return 2
            print(f"پشتیبان در {db.backup_to(args.target)} ذخیره شد.")
        elif args.action == "vacuum":
            db.vacuum()
            print("فشرده‌سازی انجام شد.")
    finally:
        db.close()
    return 0


def cmd_price(args) -> int:
    from .domain.enums import ItemCondition
    p = build_platform()
    s = p.suggest_price(args.value, condition=ItemCondition(args.condition), title=args.title)
    print(f"قیمت روزانهٔ پیشنهادی: {fmt_rial(s.daily_low)} تا {fmt_rial(s.daily_high)} "
          f"(میانه {fmt_rial(s.daily_mid)})")
    print(f"ودیعهٔ پیشنهادی: {fmt_rial(s.deposit)}")
    return 0


def cmd_badges(_args) -> int:
    from .services.badges import BadgeService
    for b in BadgeService.catalog():
        print(f"{b.icon} {b.name} — {b.description}")
    return 0


def cmd_routes(_args) -> int:
    from .api import ApiApp
    for r in ApiApp(build_platform()).router.describe():
        lock = "🔒" if r["auth"] else "  "
        print(f"{lock} {r['method']:<6} {r['path']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hamvasileh", description="ابزار خط فرمان هم‌وسیله")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="اجرای سناریوهای دمو").set_defaults(func=cmd_demo)
    seed = sub.add_parser("seed", help="ساخت دادهٔ نمونه")
    seed.add_argument("--report", action="store_true", help="نمایش داشبورد مدیر")
    seed.set_defaults(func=cmd_seed)
    search = sub.add_parser("search", help="جست‌وجوی پیشرفته روی دادهٔ نمونه")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--sort", default=SortOrder.NEWEST.value,
                        choices=[s.value for s in SortOrder])
    search.add_argument("--max-price", type=int, default=None)
    search.add_argument("--free", action="store_true")
    search.add_argument("--page", type=int, default=1)
    search.set_defaults(func=cmd_search)
    export = sub.add_parser("export", help="خروجی CSV")
    export.add_argument("what", choices=("rentals", "payments"))
    export.set_defaults(func=cmd_export)
    sub.add_parser("states", help="نمایش ماشین حالت اجاره").set_defaults(func=cmd_states)
    jal = sub.add_parser("jalali", help="تبدیل تاریخ میلادی/شمسی")
    jal.add_argument("date")
    jal.set_defaults(func=cmd_jalali)
    srv = sub.add_parser("serve", help="اجرای REST API")
    srv.add_argument("--db", default=None, help="فایل SQLite (پیش‌فرض: درون‌حافظه‌ای)")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8000)
    srv.add_argument("--seed", action="store_true", help="ساخت دادهٔ نمونه")
    srv.set_defaults(func=cmd_serve)
    db = sub.add_parser("db", help="نگهداری پایگاه دادهٔ SQLite")
    db.add_argument("action", choices=("info", "backup", "vacuum"))
    db.add_argument("path")
    db.add_argument("target", nargs="?")
    db.set_defaults(func=cmd_db)
    price = sub.add_parser("price", help="پیشنهاد قیمت منصفانه")
    price.add_argument("value", type=int)
    price.add_argument("--condition", default="good",
                       choices=("new", "like_new", "good", "fair", "worn"))
    price.add_argument("--title", default="")
    price.set_defaults(func=cmd_price)
    sub.add_parser("badges", help="فهرست نشان‌ها").set_defaults(func=cmd_badges)
    sub.add_parser("routes", help="فهرست مسیرهای API").set_defaults(func=cmd_routes)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
