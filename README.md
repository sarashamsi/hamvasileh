# هم‌وسیله (Hamvasileh) — هستهٔ نرم‌افزار

پیاده‌سازی منطق کسب‌وکار پلتفرم اشتراک/اجارهٔ وسایل میان دانشجویان، مطابق گزارش پروژه.
فقط به کتابخانهٔ استاندارد پایتون نیاز دارد (طراحی‌شده برای Python ≥ 3.9؛ روی ۳٫۱۲ تست شده است).

```bash
python -m hamvasileh            # اجرای ۵ سناریوی دمو (بخش ۸-۵ گزارش)
python -m unittest -v           # اجرای ۱۳۵ تست واحد/یکپارچگی/API/UI
python -m hamvasileh.cli --help # ابزار خط فرمان (seed، search، export، states، jalali، serve، db، price، badges، routes)
HAMVASILEH_BACKEND=sqlite python -m unittest   # همهٔ تست‌ها روی SQLite
python -m hamvasileh.cli serve --db data.db --seed  # REST API روی http://127.0.0.1:8000/api/health
pip install -r requirements-ui.txt && streamlit run ui.py   # رابط کاربری
```

## ساختار پروژه

```
hamvasileh/
├── config.py            # همهٔ پارامترهای قابل کالیبره: سطوح اعتماد، امتیازها، کارمزد، مهلت‌ها (Settings)
├── exceptions.py        # خطاهای دامنه (PlatformError و زیرکلاس‌ها)
├── clock.py             # Clock / SystemClock / FixedClock (تست‌پذیری زمان)
├── domain/              # قلب سیستم؛ بدون I/O
│   ├── enums.py         #   RentalStatus، PaymentType، ...
│   ├── state_machine.py #   جدول گذارهای مجاز چرخهٔ حیات اجاره
│   ├── trust.py         #   محاسبهٔ سطح اعتماد (تابع خالص)
│   └── models.py        #   User, Item, Rental, Payment, DamageClaim, Review, ...
├── repositories/        # ★ نقطهٔ اتصال پایگاه داده
│   ├── base.py          #   رابط‌های Repository + UnitOfWork (قرارداد ذخیره‌سازی)
│   └── memory.py        #   پیاده‌سازی درون‌حافظه‌ای (با rollback)
├── integrations/        # ★ نقطهٔ اتصال سرویس‌های بیرونی
│   ├── interfaces.py    #   UniversityVerifier, PaymentGateway, Notifier
│   └── mocks.py         #   نسخه‌های Mock
├── services/            # قوانین کسب‌وکار (هر فایل یک مسئولیت)
│   ├── identity.py      #   ثبت‌نام، احراز هویت، ورود
│   ├── catalog.py       #   دسته‌ها، نقاط امن، آگهی، جست‌وجو
│   ├── trust.py         #   سقف سطح، امتیاز مراقبت، ضدتقلب، خلاصهٔ اعتماد
│   ├── rental.py        #   درخواست ← تأیید ← پرداخت ← تحویل ← بازگشت ← بازرسی، لغو و انقضا
│   ├── escrow.py        #   Escrow: دریافت، تسویه (کارمزد/ودیعه/خسارت)، بازپرداخت
│   ├── dispute.py       #   داوری مدیر
│   ├── review.py        #   امتیاز و نظر دوطرفه
│   └── profile.py       #   پروفایل عمومی (بدون داده خصوصی)
├── app.py               # Platform: نمای واحد برای UI / REST / CLI
├── container.py         # build_platform(): تنها جایی که پیاده‌سازی‌ها انتخاب می‌شوند
└── demo.py
tests/                   # ۱۳۵ تست
```

### جریان وابستگی

```
UI / REST API  →  Platform (app.py)  →  services  →  domain
                                           │
                       ┌───────────────────┴───────────────────┐
                 repositories/base.py                  integrations/interfaces.py
                 (UnitOfWork + Repository)             (Verifier / Gateway / Notifier)
                       ▲                                       ▲
              memory.py  |  SQL (بعداً)               mocks.py  |  سرویس واقعی (بعداً)
```

سرویس‌ها فقط به رابط‌ها وابسته‌اند؛ هیچ‌جا `import` مستقیم از پیاده‌سازی نیست. انتخاب پیاده‌سازی تنها در `container.py` انجام می‌شود.

## نگاشت گزارش ← کد

| گام نمودار فعالیت | متد `Platform` |
|---|---|
| ثبت‌نام / احراز هویت / ورود | `register`، `verify_identity`، `sign_up_flow`، `login` |
| ثبت آگهی | `add_item` |
| جست‌وجو (با فیلتر سطح اعتماد) | `search_items` |
| ارسال درخواست | `request_rental` |
| بررسی پروفایل متقاضی | `renter_profile_for_owner` (و `public_profile` برای مستأجر) |
| تأیید/رد + نقطهٔ امن | `decide_request` |
| پرداخت اجاره و ودیعه (Escrow) | `pay` |
| تحویل با تصویر | `handover` |
| بازگرداندن | `return_item` |
| سالم/خسارت | `inspect_return` |
| داوری مدیر | `admin_resolve` |
| امتیاز و نظر | `rate` |
| لغو / انقضا (فاز ۲) | `cancel_rental`، `expire_overdue` |
| سطح اعتماد | `update_trust`، `trust_summary` (+ `TrustService.check_cap`) |

## اتصال پایگاه داده (گام بعد)

۱. جدول‌ها را طبق ERD بسازید (نگاشت `models.py` ← جدول مستقیم است؛ `Rental` را می‌توان به `RentalRequest` + `Contract` شکست).
۲. هر Repository را در `repositories/sql.py` پیاده کنید و یک `UnitOfWork` بنویسید که یک Session/تراکنش را نگه می‌دارد:

```python
class SqlUnitOfWork(UnitOfWork):
    def __init__(self, session_factory):
        self._sf = session_factory

    def __enter__(self):
        self.session = self._sf()
        self.users = SqlUserRepository(self.session)
        self.rentals = SqlRentalRepository(self.session)
        ...                                   # بقیهٔ repositoryها
        return self

    def commit(self):   self.session.commit()
    def rollback(self): self.session.rollback()
    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.session.close()
```

۳. در `build_platform(uow_factory=lambda: SqlUnitOfWork(SessionLocal))` بدهید. **هیچ کد سرویسی تغییر نمی‌کند.**

نکات مهم هنگام اتصال:
- ریپازیتوری درون‌حافظه‌ای عمداً مثل DB رفتار می‌کند (خواندن = کپی، ذخیره فقط با `update`)؛ پس منطق سرویس‌ها از پیش با مدل «بدون ردیابی خودکار تغییر» سازگار است.
- یکتایی `mobile` و `student_no` را با Unique Constraint هم اعمال کنید (چک برنامه‌ای شرایط رقابتی را نمی‌بندد).
- برای جلوگیری از رزرو هم‌زمان، `Rental`/`Item` را در تراکنش تأیید با `SELECT … FOR UPDATE` قفل کنید.
- `escrow_ref` کلید Idempotency درگاه است؛ درگاه واقعی باید تسویهٔ تکراری با همین کلید را بی‌اثر کند.
- اعلان‌ها پس از commit ارسال می‌شوند؛ برای تضمین کامل می‌توان آن‌ها را در جدول Outbox نوشت.

## اتصال سرویس‌های بیرونی و API

- **دانشگاه:** `UniversityVerifier.verify_student` ← SSO/ایمیل سازمانی. **پرداخت:** `PaymentGateway` ← درگاه واقعی با Escrow. **اعلان:** `Notifier` ← پیامک/Push.
- **REST:** هر متد `Platform` معادل یک Endpoint است. نگاشت پیشنهادی خطاها: `NotFoundError→404`، `ValidationError→422`، `DuplicateError→409`، `PermissionDeniedError/NotVerifiedError→403`، `InvalidStateError/DateConflictError→409`، `TrustLevelError/SafePointError→422`، `PaymentFailedError→402`.
- احراز هویت فعلی (`login`) Mock است؛ نسخهٔ واقعی باید OTP/توکن بگیرد و `user_id` را از نشست استخراج کند (نه از ورودی کاربر).

## قوانین کسب‌وکار و تصمیم‌های طراحی

قوانین گزارش (بخش ۶ و ۸-۴) همه پیاده شده‌اند. جاهایی که گزارش دقیق نبود، تصمیم زیر گرفته شد (همه در `config.py`/سرویس مربوط قابل تغییرند):

| موضوع | تصمیم |
|---|---|
| ضدتقلب | امتیاز مثبت از یک مالک فقط ۲ بار اول حساب می‌شود؛ در دفعات بعد **«اجاره خوب» هم شمرده نمی‌شود** (وگرنه شمارنده بدون امتیاز بالا می‌رفت). |
| نام سطح ۴ | در گزارش «ممنار» آمده (غلط تایپی)؛ «ممتاز» گذاشته شد. |
| سقف خسارت | مبلغ ادعا ≤ ودیعه و مبلغ تأییدشدهٔ داور ≤ مبلغ ادعا. |
| نمرهٔ مراقبت | فقط در مسیر «وسیله سالم» ثبت می‌شود. ادعای ردشده توسط داور، اثری روی اعتماد ندارد. |
| ارزش وسیله | فیلد `Item.value` افزوده شد (در ERD نیست) چون سقف سطح و سقف ودیعه به آن وابسته‌اند. |
| کارمزد | روی مبلغ اجاره (نه ودیعه)، عدد صحیح، گرد به پایین؛ `platform_fee_bps` در `Settings`. |
| رزرو هم‌زمان | هنگام تأیید، بازه‌های هم‌پوشان با اجاره‌های در وضعیت «در انتظار پرداخت/فعال/در حال اجاره» رد می‌شوند. |
| لغو | تا پیش از تحویل مجاز است؛ در حالت «فعال» اجاره و ودیعه کامل برمی‌گردد. اثر لغو روی اعتماد در فاز ۲ تعیین شود. |
| انقضا | درخواست بی‌پاسخ ۴۸ ساعت ← «منقضی»؛ تأیید پرداخت‌نشدهٔ ۲۴ ساعت ← «لغوشده». علاوه بر `expire_overdue` (برای زمان‌بند)، هر عملیات پیش از اجرا انقضای همان اجاره را بررسی می‌کند. |
| تکمیل | امتیازدهی فقط در وضعیت «تسویه‌شده» ممکن است؛ پس از ثبت هر دو طرف ← «تکمیل‌شده». |
| ثبت دفتر مالی | انواع `PAYOUT` و `FEE` به `RENT/DEPOSIT/REFUND/PENALTY` افزوده شد تا تسویه کامل در جدول `Payment` ردیابی شود. |

## افزوده‌های فاز ۲

| ماژول | قابلیت |
|---|---|
| `services/overdue.py` | حالت OVERDUE، جریمهٔ تأخیر از ودیعه، کسر امتیاز، یادآوری بازگشت/پرداخت |
| `services/appeal.py` | اعتراض به رأی داور (مهلت ۳ روزه، بررسی توسط مدیر دیگر، جبران کیف‌پول‌به‌کیف‌پول) |
| `services/referral.py` | کد معرف و پاداش امتیاز اعتماد پس از اولین اجارهٔ تکمیل‌شده |
| `services/handover_code.py` | کد یک‌بارمصرف تحویل برای تأیید حضور فیزیکی (با `require_handover_code`) |
| `services/insurance.py` | بیمهٔ اختیاری اجاره، گزارش و داوری مفقودی/سرقت (حالت LOST) |
| `services/extension.py` | تمدید اجاره با پرداخت اضافه در همان اسکرو |
| `services/promotions.py` | کد تخفیف درصدی/ثابت |
| `services/availability.py` | بازه‌های عدم دسترسی، تقویم وسیله، اولین بازهٔ آزاد |
| `services/search.py` | جست‌وجوی پیشرفته (فیلتر، مرتب‌سازی، صفحه‌بندی)، پیشنهاد، پیش‌فاکتور |
| `services/favorites.py`، `messaging.py`، `inbox.py` | علاقه‌مندی‌ها، گفت‌وگوی داخل برنامه، صندوق اعلان‌ها |
| `services/moderation.py`، `audit.py` | گزارش تخلف، تعلیق خودکار/دستی، مسدودسازی، لاگ رویدادها |
| `services/wallet.py`، `analytics.py`، `export.py` | تاریخچهٔ مالی، داشبورد مدیر، خروجی CSV/JSON |
| `domain/pricing.py`، `utils.py` | محاسبات مالی خالص، تاریخ شمسی، اعداد فارسی، صفحه‌بندی |

## افزوده‌های فاز ۳

| ماژول | قابلیت |
|---|---|
| `repositories/sqlite.py`، `serialization.py` | پایگاه دادهٔ ماندگار SQLite (فقط کتابخانهٔ استاندارد)، تراکنش با SAVEPOINT، ایندکس روی فیلدهای پرکاربرد، پشتیبان‌گیری؛ `build_platform(db_path="data.db")` |
| `api/` | REST API با توکن ورود، ۸۷ مسیر، نگاشت خطا به کد HTTP، CORS؛ `cli serve` |
| `services/qa.py` | پرسش و پاسخ عمومی روی آگهی‌ها |
| `services/wanted.py` | تابلوی نیازمندی‌ها، پیشنهاد وسیله، تطبیق خودکار با آگهی‌های جدید |
| `services/saved_search.py` | جست‌وجوی ذخیره‌شده با هشدار آگهی جدید |
| `services/waitlist.py` | صف انتظار برای وسیلهٔ رزروشده؛ اعلان هنگام آزاد شدن |
| `services/support.py` | تیکت پشتیبانی با صف اولویت‌دار و نظرسنجی رضایت |
| `services/badges.py`، `leaderboard.py`، `impact.py` | نشان‌ها، جدول برترین‌ها، اثر زیست‌محیطی |
| `services/price_advisor.py` | پیشنهاد قیمت منصفانه بر اساس ارزش، وضعیت و آگهی‌های مشابه |
| `services/views.py` | بازدیدها، «اخیراً دیده‌اید»، پربازدیدها، آمار تبدیل برای مالک |
| `services/preferences.py` | خاموش کردن اعلان‌های غیرضروری (اعلان‌های امنیتی/مالی خاموش‌شدنی نیستند) |
| `services/calendar_export.py` | خروجی تقویم `.ics` برای اجاره‌ها |
| `Item.condition`، `Item.location_note` | وضعیت ظاهری وسیلهٔ دسته‌دوم و محل تقریبی |
| `ui.py` | ۱۲ صفحه شامل کل چرخهٔ اجاره، گفت‌وگو، پنل مدیر؛ راست‌به‌چپ |

## هنوز پیاده نشده

درگاه پرداخت و پیامک واقعی، احراز هویت OTP. نقاط توسعه: `UserType`، `Category.parent_id` / `attributes_schema`، `Item.attributes`، `TRANSITIONS`.
