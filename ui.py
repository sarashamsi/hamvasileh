"""Hamvasileh UI prototype. Run: streamlit run ui.py"""
from datetime import date, timedelta
import streamlit as st
from hamvasileh.container import build_platform
from hamvasileh.integrations.mocks import MockUniversityVerifier, MockPaymentGateway, MockNotifier
from hamvasileh.repositories.memory import InMemoryDatabase, InMemoryUnitOfWork
from hamvasileh.integrations.interfaces import user_account

st.set_page_config(page_title="هم وسیله هست",page_icon="🧰",layout="wide")
st.title("🧰 هم وسیله هست")
st.caption("قرض دادن و قرض گرفتن وسایل در محیط دانشگاه — نسخه آزمایشی")

if "platform" not in st.session_state:
    st.session_state.verifier=MockUniversityVerifier()
    st.session_state.gateway=MockPaymentGateway()
    st.session_state.notifier=MockNotifier()
    db=InMemoryDatabase()
    st.session_state.platform=build_platform(verifier=st.session_state.verifier,gateway=st.session_state.gateway,
        notifier=st.session_state.notifier,uow_factory=lambda:InMemoryUnitOfWork(db))
    p0=st.session_state.platform
    admin=p0.bootstrap_admin("مدیر آزمایشی","09000000000")
    uni=p0.register_university(admin.id,"دانشگاه نمونه","example.edu","")
    safe=p0.add_safe_point(admin.id,uni.id,"کتابخانه مرکزی")
    st.session_state.admin=admin;st.session_state.university=uni;st.session_state.safe_point=safe
    st.session_state.users={};st.session_state.current_user=None

    # دیتاست فرضی اولیه: دانشجویان، کیف پول‌ها و آگهی‌های نمونه
    demo_students = [
        ("سارا احمدی", "09121110001", "4031001"),
        ("علی رضایی", "09121110002", "4031002"),
        ("نگار موسوی", "09121110003", "4031003"),
        ("محمد کریمی", "09121110004", "4031004"),
        ("زهرا قاسمی", "09121110005", "4031005"),
        ("امیرحسین مرادی", "09121110006", "4031006"),
    ]
    seeded_users = []
    for name, mobile, student_no in demo_students:
        st.session_state.verifier.register_student(uni.id, student_no, mobile)
        student = p0.sign_up_flow(name, mobile, student_no, uni.id)
        st.session_state.users[student.id] = student
        seeded_users.append(student)
        st.session_state.gateway.top_up(user_account(student.id), 8_000_000)

    demo_items = [
        (1, "ماشین حساب مهندسی کاسیو", 80000, 300000, 2500000, "آموزشی", "مناسب کلاس‌ها و امتحان؛ سالم و همراه کیف."),
        (2, "دریل شارژی", 150000, 700000, 4500000, "ابزار", "همراه شارژر و چند سری مته؛ تحویل در دانشگاه."),
        (3, "کتاب ساختمان داده", 0, 100000, 500000, "آموزشی", "قرض رایگان برای دانشجویان؛ نسخه تمیز."),
        (3, "سه‌پایه دوربین", 60000, 250000, 1800000, "الکترونیکی", "سه‌پایه سبک مناسب پروژه‌های دانشجویی."),
        (4, "ویدئو پروژکتور", 200000, 1000000, 4500000, "الکترونیکی", "برای ارائه کلاسی؛ کابل HDMI دارد."),
        (5, "چادر دو نفره", 120000, 500000, 3000000, "سفر", "سبک و مناسب برنامه‌های کوتاه طبیعت‌گردی."),
        (6, "راکت بدمینتون", 40000, 150000, 900000, "ورزشی", "دو راکت به همراه چند توپ."),
        (2, "جعبه ابزار خانگی", 50000, 200000, 1200000, "ابزار", "مجموعه آچار و پیچ‌گوشتی برای کارهای سبک."),
        (1, "هدفون روگوشی", 70000, 300000, 2200000, "الکترونیکی", "هدفون سالم برای استفاده کوتاه‌مدت."),
        (5, "میز تاشو", 50000, 250000, 1500000, "خانه", "مناسب مطالعه و کار گروهی."),
    ]
    seeded_items = []
    for owner_index, title, daily, deposit, value, category, desc in demo_items:
        item = p0.add_item(seeded_users[owner_index-1].id, title, daily, deposit, value,
                           description=f"[{category}] {desc}")
        seeded_items.append(item)

    # چند درخواست نمونه در وضعیت‌های مختلف برای نمایش سابقه فعالیت
    today = date.today()
    p0.request_rental(seeded_users[0].id, seeded_items[1].id,
                      today + timedelta(days=2), today + timedelta(days=4),
                      "برای انجام یک کار گروهی دانشگاهی نیاز دارم.")
    p0.request_rental(seeded_users[2].id, seeded_items[0].id,
                      today + timedelta(days=5), today + timedelta(days=6),
                      "برای تمرین و امتحان پایان‌ترم لازم دارم.")
    st.session_state.demo_seeded = True
    st.session_state.current_user = seeded_users[0]

p=st.session_state.platform;uni=st.session_state.university;safe=st.session_state.safe_point
def money(n):return f"{n:,} ریال"
def user_label(u):return f"{u.name} — {u.mobile}"

with st.sidebar:
    st.header("حساب آزمایشی")
    with st.form("signup"):
        new_name=st.text_input("نام")
        new_mobile=st.text_input("شماره موبایل",placeholder="09...")
        new_student=st.text_input("شماره دانشجویی")
        signup=st.form_submit_button("ثبت‌نام و ورود")
    if signup:
        try:
            st.session_state.verifier.register_student(uni.id,new_student,new_mobile)
            user=p.sign_up_flow(new_name,new_mobile,new_student,uni.id)
            st.session_state.users[user.id]=user;st.session_state.current_user=user
            st.success("حساب ایجاد شد و در این نسخه احراز هویت آزمایشی است.")
        except Exception as exc:st.error(str(exc))
    users=list(st.session_state.users.values())
    if users:
        chosen=st.selectbox("تعویض کاربر",users,format_func=user_label,
            index=max(0,next((i for i,u in enumerate(users) if u==st.session_state.current_user),0)))
        if st.button("ورود به حساب انتخاب‌شده"):st.session_state.current_user=chosen
    st.divider()
    st.caption("احراز هویت، پرداخت و ذخیره‌سازی در این نسخه mock/session هستند.")

user=st.session_state.current_user
if not user:
    st.info("برای شروع، از پنل کناری حساب آزمایشی بسازید.");st.stop()
st.success(f"کاربر فعال: {user.name} | سطح اعتماد: {p.trust_summary(user.id).level_name}")
tabs=st.tabs(["🔎 جست‌وجو","➕ ثبت وسیله","📨 درخواست‌های من","📬 درخواست‌های دریافتی","👤 پروفایل","🗂 دیتاست نمونه"])
with tabs[0]:
    st.subheader("وسایل قابل قرض")
    q=st.text_input("جست‌وجو")
    try:results=p.search_items(user.id,query=q,include_locked=True)
    except Exception as exc:results=[];st.error(str(exc))
    for listing in results:
        item=listing.item
        with st.container(border=True):
            c1,c2,c3=st.columns([3,2,1])
            c1.markdown(f"### {item.title}");c1.write(item.description or "بدون توضیح")
            c2.write(f"**روزانه:** {money(item.daily_price)}");c2.write(f"**ودیعه:** {money(item.deposit_amount)}")
            c2.write(f"**مالک:** {listing.owner_name} | سطح {listing.owner_level}")
            if listing.locked:c2.warning("محدودیت سطح اعتماد")
            else:
                with c3:
                    with st.form(f"rent_{item.id}"):
                        start=st.date_input("شروع",min_value=date.today(),key=f"s_{item.id}")
                        end=st.date_input("پایان",min_value=start,key=f"e_{item.id}")
                        msg=st.text_area("پیام",key=f"m_{item.id}")
                        submit=st.form_submit_button("ارسال درخواست")
                    if submit:
                        try:r=p.request_rental(user.id,item.id,start,end,msg);st.success(f"درخواست #{r.id} ثبت شد.")
                        except Exception as exc:st.error(str(exc))
    if not results:st.info("وسیله‌ای پیدا نشد؛ جست‌وجو فقط آگهی‌های همین دانشگاه را نشان می‌دهد.")
with tabs[1]:
    st.subheader("ثبت وسیله")
    category_name=st.selectbox("دسته",["آموزشی","الکترونیکی","ابزار","تفریحی","خانه","ورزشی","سفر","سایر"])
    with st.form("new_item"):
        title=st.text_input("نام وسیله");desc=st.text_area("توضیحات")
        price=st.number_input("قیمت روزانه (ریال؛ صفر یعنی رایگان)",min_value=0,step=10000)
        deposit=st.number_input("ودیعه (ریال)",min_value=0,step=100000)
        value=st.number_input("ارزش تقریبی (ریال)",min_value=1,step=100000)
        submit_item=st.form_submit_button("ثبت آگهی")
    if submit_item:
        try:
            item=p.add_item(user.id,title,int(price),int(deposit),int(value),description=f"[{category_name}] {desc}")
            st.success(f"آگهی «{item.title}» ثبت شد (شناسه {item.id}).")
        except Exception as exc:st.error(str(exc))
with tabs[2]:
    st.subheader("درخواست‌های ثبت‌شده توسط من")
    outgoing=[r for r in p.list_rentals(user.id) if r.renter_id==user.id]
    if not outgoing:st.info("درخواستی ندارید.")
    for r in outgoing:
        st.write(f"**#{r.id}** | وسیله {r.item_id} | {r.start_date} تا {r.end_date} | {r.status.label_fa}")
        st.caption(f"اجاره: {money(r.rent_amount)} | ودیعه: {money(r.deposit_amount)}")
        if r.status.label_fa in ("در انتظار پرداخت","تأیید شده"):
            if st.button(f"پرداخت آزمایشی درخواست #{r.id}",key=f"pay{r.id}"):
                try:p.pay(user.id,r.id);st.success("پرداخت آزمایشی انجام شد.")
                except Exception as exc:st.error(str(exc))
with tabs[3]:
    st.subheader("درخواست برای وسایل من")
    incoming=[r for r in p.list_rentals(user.id) if r.owner_id==user.id]
    if not incoming:st.info("درخواستی دریافت نکرده‌اید.")
    for r in incoming:
        st.markdown(f"**درخواست #{r.id} — وسیله {r.item_id}**")
        st.write(f"متقاضی: {r.renter_id} | {r.start_date} تا {r.end_date} | {r.status.label_fa}")
        st.caption(r.message or "بدون پیام")
        if r.status.name=="SUBMITTED":
            a,b=st.columns(2)
            if a.button("تأیید",key=f"approve{r.id}"):
                try:p.decide_request(user.id,r.id,True,safe_point_id=safe.id);st.success("تأیید شد.")
                except Exception as exc:st.error(str(exc))
            if b.button("رد",key=f"reject{r.id}"):
                try:p.decide_request(user.id,r.id,False,reason="از طریق اپ");st.info("رد شد.")
                except Exception as exc:st.error(str(exc))
with tabs[4]:
    st.subheader("پروفایل و اعتماد")
    summary=p.trust_summary(user.id)
    x,y,z=st.columns(3);x.metric("امتیاز اعتماد",summary.points);y.metric("اجاره‌های موفق",summary.good_rentals);z.metric("سطح",summary.level)
    st.write(f"**سطح فعلی:** {summary.level_name}");st.write(f"**حد ارزش مجاز:** {money(summary.max_item_value)}")
    st.markdown("### آگهی‌های من")
    with p.ctx.uow_factory() as uow:own=[it for it in uow.items.search(status=None) if it.owner_id==user.id]
    for it in own:st.write(f"- {it.title} | {money(it.daily_price)} روزانه | ارزش {money(it.value)}")
    if not own:st.caption("هنوز آگهی‌ای ثبت نکرده‌اید.")

with tabs[5]:
    st.subheader("دیتاست فرضی هم‌وسیله")
    st.caption("اطلاعات زیر ساختگی و صرفاً برای آزمایش امکانات اپلیکیشن هستند.")
    with p.ctx.uow_factory() as uow:
        all_items = uow.items.search(status=None)
    all_users = list(st.session_state.users.values()) + [st.session_state.admin]
    all_rentals = []
    for student in all_users:
        if not student.is_admin:
            all_rentals.extend(p.list_rentals(student.id))
    a,b,c = st.columns(3)
    a.metric("دانشجوی نمونه", len([x for x in all_users if not x.is_admin]))
    b.metric("وسایل ثبت‌شده", len(all_items))
    c.metric("درخواست‌های قرض", len({r.id:r for r in all_rentals}.values()))
    st.markdown("### دانشجویان ثبت‌نام‌شده")
    st.dataframe([{"نام":x.name,"شماره دانشجویی":x.student_no,"موبایل آزمایشی":x.mobile,
                   "وضعیت احراز":x.verification_status.name} for x in all_users if not x.is_admin],
                 use_container_width=True, hide_index=True)
    st.markdown("### وسایل ثبت‌شده")
    st.dataframe([{"وسیله":x.title,"مالک":next((u.name for u in all_users if u.id==x.owner_id),"-"),
                   "هزینه روزانه (ریال)":x.daily_price,"ودیعه (ریال)":x.deposit_amount,
                   "ارزش تقریبی (ریال)":x.value,"توضیحات":x.description} for x in all_items],
                 use_container_width=True, hide_index=True)
    st.markdown("### سابقه درخواست‌ها")
    unique_rentals = {r.id:r for r in all_rentals}.values()
    if unique_rentals:
        st.dataframe([{"شناسه":r.id,"وسیله":next((x.title for x in all_items if x.id==r.item_id),str(r.item_id)),
                       "درخواست‌دهنده":next((u.name for u in all_users if u.id==r.renter_id),"-"),
                       "وضعیت":r.status.label_fa,"از تاریخ":str(r.start_date),"تا تاریخ":str(r.end_date)}
                      for r in unique_rentals], use_container_width=True, hide_index=True)
