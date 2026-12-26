"""Hamvasileh UI prototype. Run: streamlit run ui.py

Every page is a small function; all business rules live in ``Platform``.
Identity, payment and storage are mocks/in-memory in this prototype.
"""
from datetime import date, timedelta

import streamlit as st

from hamvasileh.container import build_platform
from hamvasileh.domain.enums import (ItemCondition, RentalStatus as S,
                                     ReportReason, SortOrder, TicketCategory)
from hamvasileh.exceptions import PlatformError
from hamvasileh.integrations.interfaces import user_account
from hamvasileh.integrations.mocks import MockNotifier, MockPaymentGateway, MockUniversityVerifier
from hamvasileh.repositories.memory import InMemoryDatabase, InMemoryUnitOfWork
from hamvasileh.services.search import SearchFilters
from hamvasileh.utils import fmt_jalali
from ui_style import apply_theme, brand, chip, empty, html, page_header, row, section
from html import escape

st.set_page_config(page_title="هم وسیله هست", page_icon="🧰", layout="wide")
st.html(
    """
    <script>
    if (!document.getElementById("tidio-js")) {
        const s = document.createElement("script");
        s.id = "tidio-js";
        s.src = "https://code.tidio.co/imfxgv5lwcwzsuom4xp8lqrzk32anuzd.js";
        s.async = true;
        document.body.appendChild(s);
    }
    </script>
    """,
    unsafe_allow_javascript=True,
)

CATEGORIES = ["آموزشی", "الکترونیکی", "ابزار", "تفریحی", "خانه", "ورزشی", "سفر", "سایر"]
DEMO_STUDENTS = [
    ("سارا احمدی", "09121110001", "4031001"),
    ("علی رضایی", "09121110002", "4031002"),
    ("نگار موسوی", "09121110003", "4031003"),
    ("محمد کریمی", "09121110004", "4031004"),
    ("زهرا قاسمی", "09121110005", "4031005"),
    ("امیرحسین مرادی", "09121110006", "4031006"),
]
# owner index (1-based), title, daily, deposit, value, category, condition, description
DEMO_ITEMS = [
    (1, "ماشین حساب مهندسی کاسیو", 80000, 300000, 2500000, "آموزشی", ItemCondition.LIKE_NEW,
     "مناسب کلاس‌ها و امتحان؛ سالم و همراه کیف."),
    (2, "دریل شارژی", 150000, 700000, 4500000, "ابزار", ItemCondition.GOOD,
     "همراه شارژر و چند سری مته؛ تحویل در دانشگاه."),
    (3, "کتاب ساختمان داده", 0, 100000, 500000, "آموزشی", ItemCondition.FAIR,
     "قرض رایگان برای دانشجویان؛ نسخه تمیز."),
    (3, "سه‌پایه دوربین", 60000, 250000, 1800000, "الکترونیکی", ItemCondition.GOOD,
     "سه‌پایه سبک مناسب پروژه‌های دانشجویی."),
    (4, "ویدئو پروژکتور", 200000, 1000000, 4500000, "الکترونیکی", ItemCondition.GOOD,
     "برای ارائه کلاسی؛ کابل HDMI دارد."),
    (5, "چادر دو نفره", 120000, 500000, 3000000, "سفر", ItemCondition.LIKE_NEW,
     "سبک و مناسب برنامه‌های کوتاه طبیعت‌گردی."),
    (6, "راکت بدمینتون", 40000, 150000, 900000, "ورزشی", ItemCondition.WORN,
     "دو راکت به همراه چند توپ."),
    (2, "جعبه ابزار خانگی", 50000, 200000, 1200000, "ابزار", ItemCondition.GOOD,
     "مجموعه آچار و پیچ‌گوشتی برای کارهای سبک."),
    (1, "هدفون روگوشی", 70000, 300000, 2200000, "الکترونیکی", ItemCondition.GOOD,
     "هدفون سالم برای استفاده کوتاه‌مدت."),
    (5, "میز تاشو", 50000, 250000, 1500000, "خانه", ItemCondition.FAIR,
     "مناسب مطالعه و کار گروهی."),
]


# ---------------------------------------------------------------------------
# bootstrap
# ---------------------------------------------------------------------------
def seed_world() -> None:
    """Build the platform and a believable demo campus once per session."""
    ss = st.session_state
    ss.verifier, ss.gateway, ss.notifier = (MockUniversityVerifier(), MockPaymentGateway(),
                                            MockNotifier())
    db = InMemoryDatabase()
    p = build_platform(verifier=ss.verifier, gateway=ss.gateway, notifier=ss.notifier,
                       uow_factory=lambda: InMemoryUnitOfWork(db))
    admin = p.bootstrap_admin("مدیر آزمایشی", "09000000000")
    uni = p.register_university(admin.id, "دانشگاه نمونه", "example.edu", "")
    safe = p.add_safe_point(admin.id, uni.id, "کتابخانه مرکزی")
    p.add_safe_point(admin.id, uni.id, "لابی خوابگاه")
    cats = {name: p.add_category(admin.id, name).id for name in CATEGORIES}
    users = []
    for name, mobile, sno in DEMO_STUDENTS:
        ss.verifier.register_student(uni.id, sno, mobile)
        u = p.sign_up_flow(name, mobile, sno, uni.id)
        ss.gateway.top_up(user_account(u.id), 8_000_000)
        users.append(u)
    items = [p.add_item(users[o - 1].id, title, daily, dep, value, category_id=cats[cat],
                        description=desc, condition=cond)
             for o, title, daily, dep, value, cat, cond, desc in DEMO_ITEMS]
    today = date.today()
    # one finished rental so badges, leaderboard and impact have data
    r = p.request_rental(users[3].id, items[0].id, today, today + timedelta(days=2))
    r = p.decide_request(users[0].id, r.id, True, safe_point_id=safe.id)
    r = p.pay(users[3].id, r.id)
    r = p.handover(users[0].id, r.id, safe.id, ["before.jpg"])
    r = p.return_item(users[3].id, r.id, safe.id, ["after.jpg"])
    p.inspect_return(users[0].id, r.id, intact=True, care_score=5)
    p.rate(users[3].id, r.id, 5, "مالک خیلی خوش‌برخورد بود.")
    p.rate(users[0].id, r.id, 5, "وسیله را سالم برگرداند.")
    # open requests in different states
    p.request_rental(users[0].id, items[1].id, today + timedelta(days=2),
                     today + timedelta(days=4), "برای یک کار گروهی دانشگاهی نیاز دارم.")
    r2 = p.request_rental(users[2].id, items[4].id, today + timedelta(days=5),
                          today + timedelta(days=6), "برای ارائهٔ کلاسی.")
    p.decide_request(users[3].id, r2.id, True, safe_point_id=safe.id)
    q = p.ask_question(users[1].id, items[3].id, "برای دوربین‌های بزرگ هم مناسب است؟")
    p.answer_question(users[2].id, q.id, "تا ۳ کیلو را راحت تحمل می‌کند.")
    p.ask_question(users[4].id, items[1].id, "مته الماسه هم دارد؟")
    p.post_wanted(users[5].id, "اتو بخار", "برای یک مراسم، دو روز لازم دارم.",
                  max_daily_price=60_000)
    ss.platform, ss.admin, ss.university, ss.safe_point = p, admin, uni, safe
    ss.categories = cats
    ss.users = {u.id: u for u in users}
    ss.current_user = users[0]


def platform():
    return st.session_state.platform


def money(n: int) -> str:
    return "رایگان" if n == 0 else f"{n:,} ریال"


def run(action, success: str = ""):
    """Execute a platform call, show the domain error instead of a traceback."""
    try:
        result = action()
    except PlatformError as exc:
        st.error(str(exc))
        return None
    if success:
        st.success(success)
    return result


def user_name(user_id: int) -> str:
    users = st.session_state.users
    if user_id in users:
        return users[user_id].name
    return "مدیر" if user_id == st.session_state.admin.id else f"کاربر {user_id}"


def item_title(item_id: int) -> str:
    try:
        return platform().catalog.get_item(item_id).title
    except PlatformError:
        return f"وسیله {item_id}"


def category_name(category_id) -> str:
    for name, cid in st.session_state.categories.items():
        if cid == category_id:
            return name
    return "بدون دسته"


# ---------------------------------------------------------------------------
# presentation helpers
# ---------------------------------------------------------------------------
CATEGORY_ICONS = {"آموزشی": "📚", "الکترونیکی": "🔌", "ابزار": "🛠️", "تفریحی": "🎲",
                  "خانه": "🏠", "ورزشی": "🏸", "سفر": "⛺", "سایر": "📦"}
CONDITION_COLORS = {ItemCondition.NEW: "green", ItemCondition.LIKE_NEW: "green",
                    ItemCondition.GOOD: "teal", ItemCondition.FAIR: "amber",
                    ItemCondition.WORN: "gray"}
STATUS_COLORS = {S.SUBMITTED: "blue", S.AWAITING_PAYMENT: "amber", S.ACTIVE: "teal",
                 S.IN_RENTAL: "purple", S.OVERDUE: "red", S.RETURNED: "blue",
                 S.UNDER_REVIEW: "red", S.SETTLED: "green", S.COMPLETED: "green",
                 S.REJECTED: "gray", S.EXPIRED: "gray", S.CANCELLED: "gray", S.LOST: "red"}


def category_icon(category_id) -> str:
    return CATEGORY_ICONS.get(category_name(category_id), "📦")


def status_chip(status) -> str:
    return chip(status.label_fa, STATUS_COLORS.get(status, "gray"))


def price_html(daily: int) -> str:
    if daily == 0:
        return '<span class="hv-price">رایگان</span>'
    return f'<span class="hv-price">{daily:,}</span> <small>ریال / روز</small>'


# ---------------------------------------------------------------------------
# sidebar
# ---------------------------------------------------------------------------
def sidebar(pages) -> str:
    ss, p = st.session_state, platform()
    with st.sidebar:
        brand()
        people = list(ss.users.values()) + [ss.admin]
        idx = next((i for i, u in enumerate(people) if u.id == ss.current_user.id), 0)
        chosen = st.selectbox("ورود به‌عنوان", people, index=idx,
                              format_func=lambda u: ("👑 " if u.is_admin else "") + u.name)
        if chosen.id != ss.current_user.id:
            ss.current_user = chosen
            st.rerun()
        unread = len(p.notifications(chosen.id, unread_only=True))
        level = "مدیر سیستم" if chosen.is_admin else p.trust_summary(chosen.id).level_name
        html(f'<div class="hv-user">سطح: <b>{escape(level)}</b> · 🔔 {unread} اعلان تازه</div>')
        visible = [k for k, (_, admin_only) in pages.items()
                   if admin_only == chosen.is_admin or (chosen.is_admin and k in ADMIN_EXTRA)]
        page = st.radio("منو", visible, label_visibility="collapsed")
        st.divider()
        with st.expander("ثبت‌نام دانشجوی جدید"):
            with st.form("signup", border=False):
                name = st.text_input("نام")
                mobile = st.text_input("شماره موبایل", placeholder="09...")
                sno = st.text_input("شماره دانشجویی")
                ref = st.text_input("کد معرف (اختیاری)")
                if st.form_submit_button("ثبت‌نام و ورود", width="stretch", type="primary"):
                    signup(name, mobile, sno, ref)
        if not chosen.is_admin and st.button("💳 شارژ آزمایشی کیف پول", width="stretch"):
            ss.gateway.top_up(user_account(chosen.id), 5_000_000)
            st.toast("۵ میلیون ریال به کیف پول اضافه شد.")
        st.caption("نسخهٔ آزمایشی: احراز هویت، پرداخت و ذخیره‌سازی شبیه‌سازی شده‌اند.")
    return page


def signup(name: str, mobile: str, sno: str, ref: str) -> None:
    ss, p = st.session_state, platform()
    ss.verifier.register_student(ss.university.id, sno, mobile)
    if ref.strip():
        user = run(lambda: p.register_with_referral(name, mobile, sno, ss.university.id,
                                                    ref.strip()))
    else:
        user = run(lambda: p.sign_up_flow(name, mobile, sno, ss.university.id))
    if user:
        ss.gateway.top_up(user_account(user.id), 2_000_000)
        ss.users[user.id] = user
        ss.current_user = user
        st.rerun()


# ---------------------------------------------------------------------------
# pages
# ---------------------------------------------------------------------------
def page_home(user) -> None:
    p = platform()
    page_header(f"سلام {user.name} 👋", "خلاصهٔ فعالیت‌های شما در هم‌وسیله")
    home = p.home(user.id)
    c = st.columns(4)
    c[0].metric("اعلان تازه", home["unread_notifications"])
    c[1].metric("درخواست منتظر شما", home["pending_requests"])
    c[2].metric("پرسش بی‌پاسخ", home["unanswered_questions"])
    c[3].metric("نشان‌های من", home["badges"])
    imp = home["impact"]
    if imp.rentals:
        st.success(f"🌱 با اشتراک وسایل تا حالا {money(imp.money_saved)} صرفه‌جویی کرده‌اید و "
                   f"حدود {imp.co2_kg} کیلوگرم CO₂ کمتر تولید شده است.")
    left, right = st.columns(2, gap="large")
    with left, st.container(border=True):
        section("🔥 پربازدیدهای این هفته")
        trending = p.trending_items(user.id, limit=5)
        if trending:
            html("".join(row(escape(l.item.title), price_html(l.item.daily_price))
                         for l in trending))
        else:
            empty("هنوز بازدیدی ثبت نشده است.", "👀")
    with right, st.container(border=True):
        section("🕘 اخیراً دیده‌اید")
        recent = p.recently_viewed(user.id, 5)
        if recent:
            html("".join(row(escape(i.title), price_html(i.daily_price)) for i in recent))
        else:
            empty("هنوز وسیله‌ای ندیده‌اید؛ از صفحهٔ جست‌وجو شروع کنید.", "🔎")
    stats = p.impact.public_total()
    st.caption(f"در کل پلتفرم: {stats.rentals} اجارهٔ موفق و {stats.shared_days} روز اشتراک وسایل.")


def page_search(user) -> None:
    p = platform()
    page_header("جست‌وجوی وسایل", "وسایل دسته‌دوم هم‌دانشگاهی‌ها را پیدا کنید و قرض بگیرید")
    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([3, 2, 2, 2])
        query = f1.text_input("عبارت", placeholder="مثلاً دریل، کتاب، چادر ...")
        cat = f2.selectbox("دسته", ["همه"] + CATEGORIES)
        sort = f3.selectbox("مرتب‌سازی", list(SortOrder), format_func=lambda s: {
            SortOrder.NEWEST: "جدیدترین", SortOrder.PRICE_ASC: "ارزان‌ترین",
            SortOrder.PRICE_DESC: "گران‌ترین", SortOrder.VALUE_ASC: "کم‌ارزش‌ترین",
            SortOrder.VALUE_DESC: "باارزش‌ترین", SortOrder.OWNER_LEVEL: "معتبرترین مالک",
            SortOrder.TITLE: "الفبایی"}[s])
        max_price = f4.number_input("حداکثر قیمت روزانه", min_value=0, step=10000, value=0)
        a, b = st.columns([1, 3])
        free_only = a.checkbox("فقط رایگان")
    filters = SearchFilters(query=query, sort=sort, free_only=free_only,
                            max_price=int(max_price) or None, include_locked=True,
                            category_id=None if cat == "همه" else st.session_state.categories[cat])
    page = run(lambda: p.advanced_search(user.id, filters))
    if page is None:
        return
    head, save = st.columns([3, 1])
    head.markdown(f'<span class="hv-muted">{page.total} وسیله پیدا شد</span>',
                  unsafe_allow_html=True)
    with save.popover("💾 ذخیرهٔ جست‌وجو", width="stretch"):
        name = st.text_input("نام جست‌وجو", value=query or cat)
        st.caption("وقتی آگهی جدیدی مطابق این جست‌وجو ثبت شود، خبرتان می‌کنیم.")
        if st.button("ذخیره", type="primary"):
            run(lambda: p.save_search(user.id, name, query=query,
                                      category_id=filters.category_id,
                                      max_price=filters.max_price, free_only=free_only),
                "جست‌وجو ذخیره شد.")
    if not page.items:
        empty("وسیله‌ای پیدا نشد. در «نیازمندی‌ها» درخواست بگذارید تا صاحبان وسیله خبردار شوند.")
        return
    for chunk in [page.items[i:i + 3] for i in range(0, len(page.items), 3)]:
        cols = st.columns(3, gap="medium")
        for col, listing in zip(cols, chunk):
            with col:
                item_card(user, listing)


def item_card(user, listing) -> None:
    item = listing.item
    with st.container(border=True):
        chips = chip(item.condition.label_fa, CONDITION_COLORS[item.condition])
        if item.is_free:
            chips += chip("قرض رایگان", "green")
        if listing.locked:
            chips += chip("سطح بالاتر لازم", "red")
        html(f'<div class="hv-item-top"><div class="hv-item-icon">'
             f'{category_icon(item.category_id)}</div><div>{chips}</div></div>'
             f'<div class="hv-item-title">{escape(item.title)}</div>'
             f'<div class="hv-item-meta">{escape(category_name(item.category_id))} · '
             f'{escape(listing.owner_name)} (سطح {listing.owner_level})</div>'
             f'<div class="hv-desc">{escape(item.description or "بدون توضیح")}</div>'
             f'<div style="margin:.6rem 0 .2rem">{price_html(item.daily_price)}</div>'
             f'<div class="hv-muted">ودیعه: {money(item.deposit_amount)}</div>')
        if st.button("مشاهده و درخواست", key=f"open_{item.id}", width="stretch",
                     type="secondary"):
            item_dialog(user, item, listing.locked)


@st.dialog("جزئیات وسیله", width="large")
def item_dialog(user, item, locked: bool) -> None:
    item_details(user, item, locked)


def item_details(user, item, locked: bool) -> None:
    p = platform()
    page = run(lambda: p.view_item(user.id, item.id))
    if page is None:
        return
    st.markdown(f"### {category_icon(item.category_id)} {item.title}")
    owner = page["owner"]
    rating = f" · ⭐ {owner.rating_avg} ({owner.rating_count} نظر)" if owner and \
        owner.rating_avg else ""
    html(f'<div class="hv-muted">{chip(item.condition.label_fa, CONDITION_COLORS[item.condition])}'
         f' 👁 {page["views"]} بازدید · ❤️ {page["favorites"]} علاقه‌مند{rating}</div>')
    st.write(item.description or "")
    c1, c2, c3 = st.columns(3)
    c1.metric("اجارهٔ روزانه", money(item.daily_price))
    c2.metric("ودیعه", money(item.deposit_amount))
    c3.metric("ارزش تقریبی", money(item.value))
    fav_label = "💔 حذف از علاقه‌مندی‌ها" if page["is_favorite"] else "❤️ افزودن به علاقه‌مندی‌ها"
    if st.button(fav_label, key=f"fav_{item.id}"):
        run(lambda: p.toggle_favorite(user.id, item.id))
        st.rerun()

    section("📅 دسترس‌پذیری ۱۴ روز آینده")
    cal = p.item_calendar(item.id, date.today(), 14)
    html('<div class="hv-cal">' + "".join(
        f'<span class="{d.state}" title="{d.day}">{d.day.day}</span>' for d in cal) + "</div>")
    st.caption("سبز: آزاد · قرمز: رزرو شده · خاکستری: مالک قرض نمی‌دهد")

    if locked:
        st.warning("ارزش این وسیله از سقف سطح اعتماد شما بیشتر است؛ با چند اجارهٔ موفق سطحتان بالا می‌رود.")
    else:
        section("📨 درخواست اجاره")
        s_col, e_col = st.columns(2)
        start = s_col.date_input("شروع", min_value=date.today(), key=f"s_{item.id}")
        end = e_col.date_input("پایان", min_value=date.today() + timedelta(days=1),
                               value=date.today() + timedelta(days=2), key=f"e_{item.id}")
        insured = st.checkbox("بیمهٔ اختیاری مفقودی/سرقت", key=f"ins_{item.id}")
        q = run(lambda: p.quote(user.id, item.id, start, end, insured=insured)) \
            if end > start else None
        if q:
            parts = [f"{q.days} روز", f"اجاره {money(q.rent)}", f"ودیعه {money(q.deposit)}"]
            if q.insurance:
                parts.append(f"بیمه {money(q.insurance)}")
            if q.duration_discount:
                parts.append(f"تخفیف مدت {money(q.duration_discount)}")
            st.info(" · ".join(parts) + f" — جمع پرداخت: {money(q.rent + q.deposit + q.insurance)}")
        msg = st.text_area("پیام برای مالک", key=f"m_{item.id}", height=80)
        if st.button("ارسال درخواست", type="primary", key=f"req_{item.id}", width="stretch"):
            r = run(lambda: p.request_rental(user.id, item.id, start, end, msg))
            if r:
                st.success(f"درخواست #{r.id} ثبت شد و برای مالک فرستاده شد.")
        with st.expander("⏳ رزرو است؟ وارد صف انتظار شوید"):
            ws, we = st.columns(2)
            w_start = ws.date_input("از", min_value=date.today(), key=f"ws_{item.id}")
            w_end = we.date_input("تا", min_value=date.today() + timedelta(days=1),
                                  value=date.today() + timedelta(days=3), key=f"we_{item.id}")
            if st.button("ورود به صف انتظار", key=f"wl_{item.id}"):
                run(lambda: p.join_waitlist(user.id, item.id, w_start, w_end),
                    "وارد صف شدید؛ وقتی آزاد شد خبرتان می‌کنیم.")

    section("💬 پرسش و پاسخ")
    for q in page["questions"]:
        answer = escape(q.answer) if q.answer else '<span class="hv-muted">هنوز پاسخی داده نشده</span>'
        html(f'<div class="hv-msg other">❓ {escape(q.body)}</div>'
             f'<div class="hv-msg me">↩️ {answer}</div>')
    if not page["questions"]:
        st.caption("هنوز پرسشی ثبت نشده است.")
    qa1, qa2 = st.columns([4, 1])
    body = qa1.text_input("پرسش شما", key=f"askt_{item.id}", label_visibility="collapsed",
                          placeholder="پرسش خود را از مالک بپرسید ...")
    if qa2.button("ارسال", key=f"ask_{item.id}", width="stretch"):
        run(lambda: p.ask_question(user.id, item.id, body), "پرسش ارسال شد.")
    similar = p.similar_items(user.id, item.id, 3)
    if similar:
        st.caption("وسایل مشابه: " + "، ".join(l.item.title for l in similar))


def page_add_item(user) -> None:
    p = platform()
    page_header("ثبت وسیله", "وسیلهٔ بلااستفادهٔ خود را اجاره دهید و درآمد داشته باشید")
    left, right = st.columns([3, 2], gap="large")
    with left, st.container(border=True):
        cat = st.selectbox("دسته", CATEGORIES)
        title = st.text_input("نام وسیله", placeholder="مثلاً دریل شارژی بوش")
        c1, c2 = st.columns(2)
        condition = c1.selectbox("وضعیت ظاهری", list(ItemCondition), index=2,
                                 format_func=lambda c: c.label_fa)
        value = c2.number_input("ارزش تقریبی (ریال)", min_value=10000, step=100000,
                                value=2000000)
        sug = run(lambda: p.suggest_price(int(value), st.session_state.categories[cat],
                                          condition, title))
        desc = st.text_area("توضیحات", placeholder="لوازم همراه، نکات استفاده ...")
        c3, c4 = st.columns(2)
        price = c3.number_input("قیمت روزانه (ریال؛ صفر = رایگان)", min_value=0, step=10000,
                                value=sug.daily_mid if sug else 0)
        deposit = c4.number_input("ودیعه (ریال)", min_value=0, step=50000,
                                  value=min(sug.deposit, int(value)) if sug else 0)
        location = st.text_input("محل تقریبی", placeholder="مثلاً خوابگاه ۳")
        if st.button("ثبت آگهی", type="primary", width="stretch"):
            item = run(lambda: p.add_item(user.id, title, int(price), int(deposit), int(value),
                                          category_id=st.session_state.categories[cat],
                                          description=desc, condition=condition,
                                          location_note=location))
            if item:
                st.success(f"آگهی «{item.title}» ثبت شد.")
    with right, st.container(border=True):
        section("💡 قیمت پیشنهادی")
        if sug:
            st.metric("قیمت روزانهٔ منصفانه", money(sug.daily_mid))
            st.caption(f"بازهٔ مناسب: {money(sug.daily_low)} تا {money(sug.daily_high)}")
            st.metric("ودیعهٔ پیشنهادی", money(sug.deposit))
            st.caption("بر اساس آگهی‌های مشابه" if sug.basis == "market"
                       else "بر اساس ارزش و وضعیت وسیله")
        section("✔️ نکات آگهی خوب")
        st.markdown("- عنوان دقیق با برند و مدل\n- ذکر لوازم همراه\n"
                    "- ودیعهٔ متناسب با ارزش\n- پاسخ سریع به پرسش‌ها")


def page_my_items(user) -> None:
    p = platform()
    page_header("آگهی‌های من", "مدیریت آگهی‌ها، آمار بازدید و پرسش‌های بی‌پاسخ")
    insights = {i.item_id: i for i in p.item_insights(user.id)}
    items = p.my_items(user.id)
    pending = p.unanswered_questions(user.id)
    if pending:
        with st.container(border=True):
            section(f"❓ {len(pending)} پرسش بی‌پاسخ")
            for q in pending:
                st.markdown(f"**{item_title(q.item_id)}** — {user_name(q.asker_id)}: {q.body}")
                a1, a2 = st.columns([4, 1])
                ans = a1.text_input("پاسخ", key=f"at_{q.id}", label_visibility="collapsed",
                                    placeholder="پاسخ شما ...")
                if a2.button("ارسال", key=f"ans_{q.id}", width="stretch"):
                    run(lambda: p.answer_question(user.id, q.id, ans), "پاسخ ثبت شد.")
                    st.rerun()
    if not items:
        empty("هنوز آگهی‌ای ثبت نکرده‌اید.", "📦")
    for item in items:
        ins = insights.get(item.id)
        with st.container(border=True):
            a, b, c = st.columns([3, 3, 1.4], vertical_alignment="center")
            state = chip("فعال", "green") if item.is_listed else chip("غیرفعال", "gray")
            a.markdown(f'<div class="hv-item-title">{category_icon(item.category_id)} '
                       f'{escape(item.title)}</div><div>{state}'
                       f'{chip(item.condition.label_fa, CONDITION_COLORS[item.condition])}</div>'
                       f'<div style="margin-top:.4rem">{price_html(item.daily_price)}</div>',
                       unsafe_allow_html=True)
            if ins:
                b.markdown(f'<div class="hv-muted">👁 {ins.views} بازدید · ❤️ {ins.favorites} '
                           f'علاقه‌مند · 📨 {ins.requests} درخواست · نرخ تبدیل {ins.conversion}%'
                           f'</div>', unsafe_allow_html=True)
            check = run(lambda: p.check_item_price(user.id, item.id))
            if check:
                color = {"fair": "green", "free": "teal", "cheap": "amber",
                         "expensive": "red"}[check.verdict]
                b.markdown(chip(check.message, color), unsafe_allow_html=True)
            if c.button("غیرفعال کن" if item.is_listed else "فعال کن", key=f"lst_{item.id}",
                        width="stretch"):
                run(lambda: p.set_item_listed(user.id, item.id, not item.is_listed))
                st.rerun()
            queue = p.item_waitlist(user.id, item.id)
            if queue:
                st.caption(f"⏳ {len(queue)} نفر در صف انتظار این وسیله هستند.")
            with st.expander("بازهٔ عدم دسترسی (امتحان، سفر، ...)"):
                x, y, z = st.columns(3)
                bs = x.date_input("از", min_value=date.today(), key=f"bs_{item.id}")
                be = y.date_input("تا", min_value=date.today() + timedelta(days=1),
                                  key=f"be_{item.id}")
                reason = z.text_input("دلیل", key=f"br_{item.id}")
                if st.button("ثبت بازه", key=f"bb_{item.id}"):
                    run(lambda: p.add_blackout(user.id, item.id, bs, be, reason), "ثبت شد.")


def page_rentals(user) -> None:
    p = platform()
    page_header("اجاره‌های من", "پیگیری درخواست‌ها از ارسال تا تسویه")
    rentals = sorted(p.list_rentals(user.id), key=lambda r: r.id, reverse=True)
    as_renter = [r for r in rentals if r.renter_id == user.id]
    as_owner = [r for r in rentals if r.owner_id == user.id]
    t1, t2 = st.tabs([f"قرض گرفته‌ام ({len(as_renter)})", f"قرض داده‌ام ({len(as_owner)})"])
    with t1:
        for r in as_renter:
            rental_card(user, r)
        if not as_renter:
            empty("هنوز چیزی قرض نگرفته‌اید.")
    with t2:
        for r in as_owner:
            rental_card(user, r)
        if not as_owner:
            empty("هنوز درخواستی دریافت نکرده‌اید.")
    if rentals:
        st.download_button("📅 افزودن اجاره‌ها به تقویم گوشی (.ics)", p.my_calendar_ics(user.id),
                           "hamvasileh.ics", "text/calendar")


def rental_card(user, r) -> None:
    p, sp = platform(), st.session_state.safe_point
    is_owner = r.owner_id == user.id
    with st.container(border=True):
        top, actions_col = st.columns([3, 2], vertical_alignment="center")
        top.markdown(
            f'<div class="hv-item-title">#{r.id} · {escape(item_title(r.item_id))} '
            f'{status_chip(r.status)}</div>'
            f'<div class="hv-muted">{fmt_jalali(r.start_date)} تا {fmt_jalali(r.end_date)} · '
            f'{"مستأجر" if is_owner else "مالک"}: {escape(user_name(r.other_party(user.id)))}'
            f'</div><div class="hv-muted">اجاره {money(r.rent_amount)} · ودیعه '
            f'{money(r.deposit_amount)}</div>', unsafe_allow_html=True)
        actions = rental_actions(user, r, is_owner, sp.id)
        if actions:
            cols = actions_col.columns(len(actions))
            for col, (label, fn, msg, primary) in zip(cols, actions):
                if col.button(label, key=f"{label}_{r.id}", width="stretch",
                              type="primary" if primary else "secondary"):
                    if run(fn, msg) is not None:
                        st.rerun()
        if r.message:
            st.caption(f"💬 {r.message}")
        if is_owner and r.status is S.RETURNED:
            inspect_form(user, r)
        if r.status is S.SETTLED and not p.has_rated(user.id, r.id):
            with st.form(f"rate_{r.id}", border=False):
                a, b, c = st.columns([1, 3, 1], vertical_alignment="bottom")
                stars = a.selectbox("امتیاز", [5, 4, 3, 2, 1], format_func=lambda n: "⭐" * n)
                comment = b.text_input("نظر شما دربارهٔ طرف مقابل")
                if c.form_submit_button("ثبت", width="stretch"):
                    run(lambda: p.rate(user.id, r.id, stars, comment), "امتیاز ثبت شد.")
        with st.expander("گفت‌وگو"):
            thread = p.message_thread(user.id, r.id)
            for m in thread:
                side = "me" if m.sender_id == user.id else "other"
                html(f'<div class="hv-msg {side}">{escape(m.body)}</div>')
            if not thread:
                st.caption("هنوز پیامی رد و بدل نشده است.")
            with st.form(f"msg_{r.id}", border=False, clear_on_submit=True):
                a, b = st.columns([4, 1])
                body = a.text_input("پیام", label_visibility="collapsed",
                                    placeholder="پیام بنویسید ...")
                if b.form_submit_button("ارسال", width="stretch"):
                    run(lambda: p.send_message(user.id, r.id, body))
                    st.rerun()


def rental_actions(user, r, is_owner: bool, sp_id: int):
    """(label, action, success message, primary?) buttons valid in the current state."""
    p, out = platform(), []
    if is_owner and r.status is S.SUBMITTED:
        out += [("تأیید", lambda: p.decide_request(user.id, r.id, True, safe_point_id=sp_id),
                 "تأیید شد.", True),
                ("رد", lambda: p.decide_request(user.id, r.id, False, reason="از طریق اپ"),
                 "رد شد.", False)]
    if not is_owner and r.status is S.AWAITING_PAYMENT:
        out.append(("پرداخت", lambda: p.pay(user.id, r.id), "پرداخت انجام شد.", True))
    if is_owner and r.status is S.ACTIVE:
        out.append(("تحویل دادم", lambda: p.handover(user.id, r.id, sp_id, ["handover.jpg"]),
                    "تحویل ثبت شد.", True))
    if not is_owner and r.status in (S.IN_RENTAL, S.OVERDUE):
        out.append(("برگرداندم", lambda: p.return_item(user.id, r.id, sp_id, ["return.jpg"]),
                    "بازگشت ثبت شد.", True))
    if r.status in (S.SUBMITTED, S.AWAITING_PAYMENT, S.ACTIVE):
        out.append(("لغو", lambda: p.cancel_rental(user.id, r.id, "لغو از طریق اپ"),
                    "لغو شد.", False))
    return out


def inspect_form(user, r) -> None:
    p = platform()
    with st.form(f"insp_{r.id}"):
        st.markdown("**بازرسی وسیلهٔ برگشتی**")
        a, b, c = st.columns(3)
        intact = a.radio("وضعیت", ["سالم", "آسیب دیده"], horizontal=True)
        care = b.slider("نمرهٔ مراقبت", 1, 5, 5)
        claim = c.number_input("مبلغ خسارت", min_value=0, max_value=r.deposit_amount,
                               step=10000)
        if st.form_submit_button("ثبت بازرسی", type="primary"):
            if intact == "سالم":
                run(lambda: p.inspect_return(user.id, r.id, True, care_score=care), "تسویه شد.")
            else:
                run(lambda: p.inspect_return(user.id, r.id, False, claimed_amount=int(claim),
                                             evidence=["damage.jpg"]),
                    "ادعای خسارت برای داوری مدیر ارسال شد.")


def page_wanted(user) -> None:
    p = platform()
    page_header("تابلوی نیازمندی‌ها",
                "دنبال وسیله‌ای هستید که آگهی ندارد؟ درخواست بگذارید تا صاحبان وسیله پیشنهاد دهند")
    with st.expander("➕ ثبت درخواست جدید", expanded=False):
        with st.form("wanted", border=False):
            a, b = st.columns([3, 1])
            title = a.text_input("دنبال چه هستید؟")
            max_price = b.number_input("حداکثر قیمت روزانه", min_value=0, step=10000)
            desc = st.text_area("توضیح", height=80)
            if st.form_submit_button("ثبت درخواست", type="primary"):
                run(lambda: p.post_wanted(user.id, title, desc, int(max_price) or None),
                    "درخواست ثبت شد؛ اگر آگهی مطابقی ثبت شود خبرتان می‌کنیم.")
    t1, t2 = st.tabs(["درخواست‌های دیگران", "درخواست‌های من"])
    my_items = [i for i in p.my_items(user.id) if i.is_listed]
    with t1:
        board = p.wanted_board(user.id)
        if not board:
            empty("درخواست بازی در دانشگاه شما نیست.", "📋")
        for ad in board:
            with st.container(border=True):
                a, b = st.columns([3, 2], vertical_alignment="center")
                limit = chip(f"تا {ad.max_daily_price:,} ریال در روز", "amber") \
                    if ad.max_daily_price else ""
                a.markdown(f'<div class="hv-item-title">{escape(ad.title)} {limit}</div>'
                           f'<div class="hv-muted">{escape(user_name(ad.user_id))} · '
                           f'{escape(ad.description)}</div>', unsafe_allow_html=True)
                if my_items:
                    choice = b.selectbox("وسیلهٔ من", my_items, key=f"wo_{ad.id}",
                                         format_func=lambda i: i.title,
                                         label_visibility="collapsed")
                    if b.button("پیشنهاد بده", key=f"wb_{ad.id}", width="stretch"):
                        run(lambda: p.offer_for_wanted(user.id, ad.id, choice.id),
                            "پیشنهاد ارسال شد.")
    with t2:
        mine = p.my_wanted(user.id)
        if not mine:
            empty("هنوز درخواستی ثبت نکرده‌اید.")
        for ad in mine:
            with st.container(border=True):
                state = chip("باز", "green") if ad.is_open else chip("بسته", "gray")
                st.markdown(f'<div class="hv-item-title">{escape(ad.title)} {state}</div>',
                            unsafe_allow_html=True)
                offers = p.wanted_offers(user.id, ad.id)
                matches = p.wanted_matches(user.id, ad.id) if ad.is_open else []
                if offers:
                    st.markdown("**پیشنهادها:** " + "، ".join(i.title for i in offers))
                if matches:
                    st.markdown("**آگهی‌های مطابق:** " + "، ".join(i.title for i in matches))
                if ad.is_open:
                    a, b, _ = st.columns([1, 1, 3])
                    if a.button("پیدا کردم", key=f"wf_{ad.id}", type="primary", width="stretch"):
                        run(lambda: p.close_wanted(user.id, ad.id, True))
                        st.rerun()
                    if b.button("بستن", key=f"wc_{ad.id}", width="stretch"):
                        run(lambda: p.close_wanted(user.id, ad.id, False))
                        st.rerun()


def page_saved(user) -> None:
    p = platform()
    page_header("ذخیره‌شده‌ها", "علاقه‌مندی‌ها، جست‌وجوهای ذخیره‌شده و صف انتظار")
    t1, t2, t3 = st.tabs(["❤️ علاقه‌مندی‌ها", "🔔 جست‌وجوهای ذخیره‌شده", "⏳ صف انتظار"])
    with t1:
        favs = p.favorite_items(user.id)
        if favs:
            with st.container(border=True):
                html("".join(row(f"{category_icon(i.category_id)} {escape(i.title)}",
                                 price_html(i.daily_price)) for i in favs))
        else:
            empty("هنوز وسیله‌ای را نشان نکرده‌اید.", "🤍")
    with t2:
        searches = p.saved_search_list(user.id)
        if not searches:
            empty("از صفحهٔ جست‌وجو، جست‌وجوی دلخواه را ذخیره کنید.", "🔎")
        for s in searches:
            with st.container(border=True):
                a, b, c = st.columns([4, 1, 1], vertical_alignment="center")
                alert = chip("هشدار فعال", "green") if s.alerts else chip("بی‌صدا", "gray")
                a.markdown(f'<b>{escape(s.name)}</b> {alert}<div class="hv-muted">'
                           f'«{escape(s.query or "—")}» · {s.match_count} آگهی جدید</div>',
                           unsafe_allow_html=True)
                if b.button("🔕" if s.alerts else "🔔", key=f"sa_{s.id}", width="stretch"):
                    run(lambda: p.set_saved_search_alerts(user.id, s.id, not s.alerts))
                    st.rerun()
                if c.button("حذف", key=f"sd_{s.id}", width="stretch"):
                    run(lambda: p.delete_saved_search(user.id, s.id))
                    st.rerun()
    with t3:
        entries = p.my_waitlist(user.id)
        if not entries:
            empty("در صف انتظار هیچ وسیله‌ای نیستید.", "⏳")
        for e in entries:
            with st.container(border=True):
                a, b = st.columns([4, 1], vertical_alignment="center")
                state = chip("آزاد شد", "green") if e.notified else chip("در صف", "amber")
                a.markdown(f'<b>{escape(item_title(e.item_id))}</b> {state}<div class="hv-muted">'
                           f'{fmt_jalali(e.start_date)} تا {fmt_jalali(e.end_date)}</div>',
                           unsafe_allow_html=True)
                if b.button("خروج", key=f"wl_out_{e.id}", width="stretch"):
                    run(lambda: p.leave_waitlist(user.id, e.item_id))
                    st.rerun()


def page_inbox(user) -> None:
    p = platform()
    page_header("اعلان‌ها", "همهٔ رویدادهای حساب شما در یک‌جا")
    t1, t2 = st.tabs(["صندوق اعلان‌ها", "تنظیمات"])
    with t1:
        notes = p.notifications(user.id)[:50]
        if notes and st.button("همه را خوانده‌شده کن"):
            p.mark_all_notifications_read(user.id)
            st.rerun()
        if notes:
            with st.container(border=True):
                html("".join(row(("🔵 " if not n.read else "⚪ ") + escape(n.message),
                                 f'<span class="hv-muted">{fmt_jalali(n.created_at.date()) if n.created_at else ""}</span>')
                             for n in notes))
        else:
            empty("اعلانی ندارید.", "🔕")
    with t2:
        muted = set(p.muted_notifications(user.id))
        labels = {k: k.value for k in p.preferences.mutable_kinds()}
        selected = st.multiselect("این نوع اعلان‌ها پیامک نشوند (در صندوق برنامه می‌مانند)",
                                  list(labels), default=[k for k in labels if k in muted],
                                  format_func=lambda k: labels[k])
        st.caption("اعلان‌های امنیتی و مالی همیشه ارسال می‌شوند.")
        if st.button("ذخیرهٔ تنظیمات", type="primary"):
            run(lambda: p.preferences.set_muted(user.id, selected), "ذخیره شد.")


def page_profile(user) -> None:
    p = platform()
    page_header("پروفایل من", "اعتماد، کیف پول، نشان‌ها و اثر زیست‌محیطی")
    summary = p.trust_summary(user.id)
    a, b, c, d = st.columns(4)
    a.metric("سطح", summary.level_name)
    b.metric("امتیاز اعتماد", summary.points)
    c.metric("اجاره‌های موفق", summary.good_rentals)
    d.metric("سقف ارزش وسیله", money(summary.max_item_value))
    t1, t2, t3, t4 = st.tabs(["💳 کیف پول", "🏅 نشان‌ها", "🌱 اثر من", "🎁 دعوت دوستان"])
    with t1:
        wallet = p.wallet_summary(user.id)
        w1, w2, w3 = st.columns(3)
        w1.metric("موجودی", money(wallet.balance or 0))
        w2.metric("درآمد از اجاره دادن", money(wallet.earned))
        w3.metric("هزینهٔ خالص", money(wallet.net_spent))
        history = p.wallet_history(user.id)
        if history:
            st.dataframe([{"نوع": x.type.value, "مبلغ (ریال)": x.amount, "اجاره": x.rental_id}
                          for x in history], hide_index=True, width="stretch")
        else:
            empty("هنوز تراکنشی ندارید.", "💳")
    with t2:
        badges = p.badges_of(user.id)
        for chunk in [badges[i:i + 4] for i in range(0, len(badges), 4)]:
            cols = st.columns(4)
            for col, badge in zip(cols, chunk):
                col.markdown(f'<div class="hv-badge {"" if badge.earned else "locked"}">'
                             f'<div class="icon">{badge.icon}</div>'
                             f'<div class="name">{escape(badge.name)}</div>'
                             f'<div class="desc">{escape(badge.description)}</div></div>',
                             unsafe_allow_html=True)
            st.write("")
    with t3:
        imp = p.my_impact(user.id)
        i1, i2, i3, i4 = st.columns(4)
        i1.metric("اجارهٔ موفق", imp.rentals)
        i2.metric("روز اشتراک", imp.shared_days)
        i3.metric("صرفه‌جویی", money(imp.money_saved))
        i4.metric("CO₂ کمتر", f"{imp.co2_kg} kg")
        st.caption(f"معادل جذب سالانهٔ {imp.trees_equivalent} درخت (برآورد تقریبی).")
    with t4:
        st.code(p.referral_code(user.id))
        st.caption("دوستتان هنگام ثبت‌نام این کد را وارد کند؛ پس از اولین اجاره هر دو امتیاز می‌گیرید.")
        st.download_button("⬇️ دریافت همهٔ داده‌های من (JSON)", p.export_my_data(user.id),
                           "my-data.json", "application/json")


def ranking(rows, fmt) -> None:
    if not rows:
        empty("هنوز داده‌ای نیست.", "🏁")
        return
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    html("".join(f'<div class="hv-rank"><span class="pos">{medals.get(r.rank, r.rank)}</span>'
                 f'<span class="who">{escape(r.name)}</span>'
                 f'<span class="score">{fmt(r.score)}</span></div>' for r in rows))


def page_leaderboard(user) -> None:
    p = platform()
    page_header("برترین‌ها", "فعال‌ترین و معتبرترین اعضای دانشگاه")
    a, b, c = st.columns(3, gap="medium")
    with a, st.container(border=True):
        section("بیشترین امانت‌دهی")
        ranking(p.leaderboard_lenders(user.id), lambda s: f"{int(s)} اجاره")
    with b, st.container(border=True):
        section("بهترین امتیاز")
        ranking(p.leaderboard_rated(user.id, min_reviews=1), lambda s: f"⭐ {s}")
    with c, st.container(border=True):
        section("معتمدترین‌ها")
        ranking(p.leaderboard_trusted(user.id), lambda s: f"{int(s)} امتیاز")
    with st.container(border=True):
        section("دانشگاه‌ها")
        html("".join(row(f"{u.rank}. {escape(u.name)}",
                         f"{u.completed_rentals} اجارهٔ موفق · {u.members} عضو")
                     for u in p.university_ranking()))


def page_support(user) -> None:
    p = platform()
    page_header("پشتیبانی", "سؤال یا مشکلی دارید؟ با ما در میان بگذارید")
    with st.expander("➕ تیکت جدید", expanded=not p.my_tickets(user.id)):
        with st.form("ticket", border=False):
            a, b = st.columns([3, 1])
            subject = a.text_input("موضوع")
            category = b.selectbox("دسته", list(TicketCategory), format_func=lambda c: c.label_fa)
            body = st.text_area("شرح مشکل", height=100)
            if st.form_submit_button("ارسال تیکت", type="primary"):
                run(lambda: p.open_ticket(user.id, subject, body, category), "تیکت ثبت شد.")
    for t in p.my_tickets(user.id):
        ticket_view(user, t)
    with st.expander("🚩 گزارش تخلف یک کاربر"):
        others = [u for u in st.session_state.users.values() if u.id != user.id]
        a, b = st.columns(2)
        target = a.selectbox("کاربر", others, format_func=lambda u: u.name)
        reason = b.selectbox("دلیل", list(ReportReason), format_func=lambda r: r.label_fa)
        details = st.text_input("توضیح")
        if st.button("ثبت گزارش"):
            run(lambda: p.report_user(user.id, target.id, reason, details), "گزارش ثبت شد.")


TICKET_COLORS = {"open": "blue", "answered": "green", "pending": "amber", "closed": "gray"}


def ticket_view(user, t) -> None:
    p = platform()
    with st.container(border=True):
        st.markdown(f'<div class="hv-item-title">#{t.id} · {escape(t.subject)} '
                    f'{chip(t.status.label_fa, TICKET_COLORS[t.status.value])}'
                    f'{chip(t.category.label_fa)}</div>', unsafe_allow_html=True)
        for m in p.ticket_thread(user.id, t.id):
            side = "me" if m.author_id == user.id else "other"
            who = "🛟 پشتیبانی" if m.from_staff else user_name(m.author_id)
            html(f'<div class="hv-msg {side}"><b>{escape(who)}:</b> {escape(m.body)}</div>')
        if not t.is_closed:
            with st.form(f"tr_{t.id}", border=False, clear_on_submit=True):
                body = st.text_input("پاسخ", label_visibility="collapsed",
                                     placeholder="پاسخ خود را بنویسید ...")
                a, b, _ = st.columns([1, 1, 3])
                send = a.form_submit_button("ارسال", type="primary", width="stretch")
                close = b.form_submit_button("بستن تیکت", width="stretch")
            if send:
                run(lambda: p.reply_ticket(user.id, t.id, body))
                st.rerun()
            if close:
                run(lambda: p.close_ticket(user.id, t.id))
                st.rerun()
        elif t.satisfaction is None and t.user_id == user.id:
            a, b = st.columns([3, 1], vertical_alignment="bottom")
            stars = a.selectbox("رضایت شما", [5, 4, 3, 2, 1], key=f"ts_{t.id}",
                                format_func=lambda n: "⭐" * n)
            if b.button("ثبت", key=f"tsb_{t.id}", width="stretch"):
                run(lambda: p.rate_ticket(user.id, t.id, stars), "ممنون از بازخورد شما.")


def page_admin(user) -> None:
    p = platform()
    page_header("پنل مدیریت", "نمای کلی پلتفرم، داوری، پشتیبانی و گزارش‌ها")
    d = p.dashboard(user.id)
    c = st.columns(5)
    c[0].metric("کاربران", d.users)
    c[1].metric("وسایل", d.items)
    c[2].metric("اجاره‌ها", d.rentals)
    c[3].metric("کارمزد پلتفرم", money(d.platform_fees))
    c[4].metric("نرخ تکمیل", f"{d.completion_rate}%")
    with st.container(border=True):
        section("وضعیت اجاره‌ها")
        st.bar_chart({S(k).label_fa: v for k, v in d.by_status.items()}, color="#14b8a6",
                     height=220)
    t1, t2, t3, t4 = st.tabs(["⚖️ داوری خسارت", "🛟 پشتیبانی", "🚩 گزارش‌های تخلف", "⬇️ خروجی‌ها"])
    with t1:
        disputes = p.pending_disputes(user.id)
        if not disputes:
            empty("پروندهٔ بازی وجود ندارد.", "⚖️")
        for r in disputes:
            with st.form(f"dsp_{r.id}"):
                st.markdown(f"**اجارهٔ #{r.id} — {item_title(r.item_id)}** · ودیعه "
                            f"{money(r.deposit_amount)}")
                amount = st.number_input("مبلغ تأییدشده", 0, r.deposit_amount, 0, 10000)
                a, b, _ = st.columns([1, 1, 3])
                if a.form_submit_button("تأیید خسارت", type="primary", width="stretch"):
                    run(lambda: p.admin_resolve(user.id, r.id, True, int(amount)), "ثبت شد.")
                if b.form_submit_button("رد ادعا", width="stretch"):
                    run(lambda: p.admin_resolve(user.id, r.id, False), "ثبت شد.")
    with t2:
        stats = p.support_stats(user.id)
        s1, s2, s3 = st.columns(3)
        s1.metric("کل تیکت‌ها", stats.total)
        s2.metric("بدون مسئول", stats.unassigned)
        s3.metric("میانگین رضایت", stats.avg_satisfaction or "-")
        queue = p.support_queue(user.id)
        if not queue:
            empty("تیکت منتظری نیست.", "✅")
        for t in queue:
            ticket_view(user, t)
    with t3:
        reports = p.open_reports(user.id)
        if not reports:
            empty("گزارش بازی وجود ندارد.", "✅")
        for rep in reports:
            with st.container(border=True):
                a, b, c2 = st.columns([4, 1, 1], vertical_alignment="center")
                a.markdown(f"**{user_name(rep.reporter_id)}** ← **{user_name(rep.reported_id)}**"
                           f" · {rep.reason.label_fa} {rep.details}")
                if b.button("رد", key=f"rd_{rep.id}", width="stretch"):
                    run(lambda: p.close_report(user.id, rep.id, False))
                    st.rerun()
                if c2.button("تعلیق", key=f"rs_{rep.id}", type="primary", width="stretch"):
                    run(lambda: p.suspend_user(user.id, rep.reported_id, rep.reason.label_fa))
                    run(lambda: p.close_report(user.id, rep.id, True))
                    st.rerun()
    with t4:
        a, b = st.columns(2)
        a.download_button("اجاره‌ها (CSV)", p.export_rentals_csv(user.id), "rentals.csv",
                          width="stretch")
        b.download_button("پرداخت‌ها (CSV)", p.export_payments_csv(user.id), "payments.csv",
                          width="stretch")
        imp = p.platform_impact(user.id)
        st.caption(f"اثر کل پلتفرم: {imp.rentals} اجاره و حدود {imp.co2_kg} کیلوگرم CO₂ کمتر.")


PAGES = {
    "🏠  خانه": (page_home, False),
    "🔎  جست‌وجو": (page_search, False),
    "➕  ثبت وسیله": (page_add_item, False),
    "📦  آگهی‌های من": (page_my_items, False),
    "📨  اجاره‌ها": (page_rentals, False),
    "📋  نیازمندی‌ها": (page_wanted, False),
    "❤️  ذخیره‌شده‌ها": (page_saved, False),
    "🔔  اعلان‌ها": (page_inbox, False),
    "👤  پروفایل": (page_profile, False),
    "🏆  برترین‌ها": (page_leaderboard, False),
    "🛟  پشتیبانی": (page_support, False),
    "👑  مدیریت": (page_admin, True),
}
ADMIN_EXTRA = ("🏆  برترین‌ها",)


def main() -> None:
    apply_theme()
    if "platform" not in st.session_state:
        seed_world()
    page = sidebar(PAGES)
    PAGES[page][0](st.session_state.current_user)


main()
