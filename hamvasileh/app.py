"""``Platform`` facade: the single entry point for a UI / REST API / CLI.

It only delegates; every rule lives in the services. Method names follow the
activity-diagram -> code mapping of the report (section 8-3).
"""
from datetime import date
from typing import Any, Dict, List, Optional, Sequence

from .domain.enums import (AuditAction, CouponKind, ItemCondition, NotificationKind,
                           ReportReason, TicketCategory)
from .domain.enums import RentalStatus as S
from .domain.models import (Appeal, Blackout, Block, Category, Coupon, ExtensionRequest,
                            Favorite, InboxEntry, Item, LossReport, Message, Payment, Rental,
                            SafePoint, University, User, UserReport)
from .services.analytics import AnalyticsService, Dashboard, OwnerStats
from .services.appeal import AppealService
from .services.audit import AuditService
from .services.availability import AvailabilityService, DayState
from .services.export import ExportService
from .services.extension import ExtensionService
from .services.favorites import FavoriteService
from .services.handover_code import HandoverCodeService
from .services.inbox import InboxService
from .services.insurance import InsuranceService
from .services.messaging import MessagingService
from .services.moderation import ModerationService
from .services.overdue import LatePreview, OverdueService
from .services.promotions import PromotionService
from .services.referral import ReferralService
from .services.search import SearchFilters, SearchService
from .services.wallet import WalletService, WalletSummary
from .domain import pricing
from .utils import Page
from .services.catalog import CatalogService, ItemListing
from .services.dispute import DisputeService
from .services.escrow import EscrowService
from .services.identity import IdentityService
from .services.profile import Profile, ProfileService
from .services.rental import RentalService
from .services.review import ReviewService
from .services.trust import TrustChange, TrustService, TrustSummary
from .services.context import ServiceContext
# -- phase 3 --
from .domain.models import (Question, SavedSearch, SupportTicket, TicketMessage,
                            WaitlistEntry, WantedAd)
from .services.badges import BadgeService, BadgeView
from .services.calendar_export import CalendarExportService
from .services.impact import Impact, ImpactService
from .services.leaderboard import LeaderboardRow, LeaderboardService, UniversityRow
from .services.preferences import PreferenceService
from .services.price_advisor import PriceAdvisor, PriceCheck, PriceSuggestion
from .services.qa import QuestionService
from .services.saved_search import SavedSearchService
from .services.support import SupportService, SupportStats
from .services.views import ItemInsight, ItemViewService
from .services.waitlist import WaitlistService
from .services.wanted import WantedService


class Platform:
    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx
        trust = TrustService(ctx)
        escrow = EscrowService(ctx)
        self.identity = IdentityService(ctx)
        self.catalog = CatalogService(ctx, trust)
        self.trust = trust
        self.rentals = RentalService(ctx, trust, escrow)
        self.disputes = DisputeService(ctx, trust, escrow)
        self.reviews = ReviewService(ctx)
        self.profiles = ProfileService(ctx, trust)
        # -- phase 2 ------------------------------------------------------
        self.codes = HandoverCodeService(ctx)
        self.rentals.attach_codes(self.codes)
        self.overdue = OverdueService(ctx)
        self.appeals = AppealService(ctx, trust, escrow)
        self.referrals = ReferralService(ctx, self.identity, trust)
        self.insurance = InsuranceService(ctx, trust, escrow)
        self.favorites = FavoriteService(ctx)
        self.messages = MessagingService(ctx)
        self.inbox = InboxService(ctx)
        self.availability = AvailabilityService(ctx)
        self.moderation = ModerationService(ctx)
        self.audit = AuditService(ctx)
        self.promotions = PromotionService(ctx)
        self.wallet = WalletService(ctx)
        self.extensions = ExtensionService(ctx, escrow)
        self.search = SearchService(ctx, self.catalog, self.availability, self.favorites)
        self.analytics = AnalyticsService(ctx)
        self.exports = ExportService(ctx)
        # -- phase 3 ------------------------------------------------------
        self.questions = QuestionService(ctx)
        self.wanted = WantedService(ctx)
        self.saved_searches = SavedSearchService(ctx, self.search)
        self.waitlist = WaitlistService(ctx, self.availability)
        self.support = SupportService(ctx)
        self.badges = BadgeService(ctx)
        self.prices = PriceAdvisor(ctx)
        self.views = ItemViewService(ctx, self.catalog)
        self.preferences = PreferenceService(ctx)
        self.leaderboard = LeaderboardService(ctx)
        self.impact = ImpactService(ctx)
        self.calendar = CalendarExportService(ctx)

    def _log(self, actor_id: Optional[int], action: AuditAction, entity: str,
             entity_id: Optional[int], details: str = "") -> None:
        self.audit.record(actor_id, action, entity, entity_id, details)

    def _log_rental(self, actor_id: int, action: AuditAction, rental: Rental) -> Rental:
        self._log(actor_id, action, "rental", rental.id, rental.status.value)
        return rental

    # -- administration / bootstrap --------------------------------------
    def bootstrap_admin(self, name: str, mobile: str) -> User:
        return self.identity.bootstrap_admin(name, mobile)

    def register_university(self, admin_id: int, name: str, email_domain: str = "",
                            city: str = "") -> University:
        return self.identity.register_university(admin_id, name, email_domain, city)

    def add_category(self, admin_id: int, name: str, parent_id: Optional[int] = None,
                     attributes_schema: Optional[Dict[str, Any]] = None) -> Category:
        return self.catalog.add_category(admin_id, name, parent_id, attributes_schema)

    def add_safe_point(self, admin_id: int, university_id: int, name: str) -> SafePoint:
        return self.catalog.add_safe_point(admin_id, university_id, name)

    def list_safe_points(self, university_id: int) -> List[SafePoint]:
        return self.catalog.list_safe_points(university_id)

    # -- identity (UC-01..03) --------------------------------------------
    def register(self, name: str, mobile: str, student_no: str, university_id: int) -> User:
        return self.identity.register(name, mobile, student_no, university_id)

    def verify_identity(self, user_id: int) -> bool:
        return self.identity.verify_identity(user_id)

    def sign_up_flow(self, name: str, mobile: str, student_no: str, university_id: int) -> User:
        return self.identity.sign_up_flow(name, mobile, student_no, university_id)

    def login(self, mobile: str) -> User:
        return self.identity.login(mobile)

    def get_user(self, user_id: int) -> User:
        """Own account record (for the logged-in user's settings screens)."""
        return self.identity.get_user(user_id)

    # -- items (UC-04, UC-05) ---------------------------------------------
    def add_item(self, owner_id: int, title: str, daily_price: int, deposit_amount: int,
                 value: int, category_id: Optional[int] = None, description: str = "",
                 images: Sequence[str] = (), attributes: Optional[Dict[str, Any]] = None,
                 condition: ItemCondition = ItemCondition.GOOD,
                 location_note: str = "") -> Item:
        item = self.catalog.add_item(owner_id, title, daily_price, deposit_amount, value,
                                     category_id, description, images, attributes,
                                     condition, location_note)
        self._log(owner_id, AuditAction.CREATE, "item", item.id, item.title)
        self._announce_listing(item)
        self.badges.evaluate(owner_id)
        return item

    def set_item_listed(self, owner_id: int, item_id: int, listed: bool) -> Item:
        was_listed = self.catalog.get_item(item_id).is_listed
        item = self.catalog.set_item_listed(owner_id, item_id, listed)
        if listed and not was_listed:
            self.favorites.notify_relisted(item)
            self.waitlist.on_period_freed(item.id)
        return item

    def _announce_listing(self, item: Item) -> Dict[str, int]:
        """Fan a new listing out to matching wanted ads and saved searches."""
        return {"wanted": self.wanted.notify_new_item(item),
                "saved_searches": self.saved_searches.notify_new_item(item)}

    def _freed(self, rental: Rental) -> Rental:
        """A booking was dropped: wake up the item's waitlist."""
        self.waitlist.on_period_freed(rental.item_id)
        return rental

    def search_items(self, user_id: int, query: str = "", category_id: Optional[int] = None,
                     include_locked: bool = False) -> List[ItemListing]:
        return self.catalog.search_items(user_id, query, category_id, include_locked)

    # -- profiles -----------------------------------------------------------
    def public_profile(self, viewer_id: int, user_id: int) -> Profile:
        return self.profiles.public_profile(viewer_id, user_id)

    def renter_profile_for_owner(self, owner_id: int, rental_id: int) -> Profile:
        return self.profiles.renter_profile_for_owner(owner_id, rental_id)

    # -- rental lifecycle (UC-06..UC-15) -----------------------------------
    def request_rental(self, renter_id: int, item_id: int, start_date: date, end_date: date,
                       message: str = "") -> Rental:
        return self._log_rental(renter_id, AuditAction.CREATE, self.rentals.request_rental(
            renter_id, item_id, start_date, end_date, message))

    def decide_request(self, owner_id: int, rental_id: int, approve: bool,
                       safe_point_id: Optional[int] = None, reason: str = "") -> Rental:
        rental = self._log_rental(owner_id, AuditAction.DECIDE, self.rentals.decide_request(
            owner_id, rental_id, approve, safe_point_id, reason))
        return rental if approve else self._freed(rental)

    def pay(self, renter_id: int, rental_id: int) -> Rental:
        return self._log_rental(renter_id, AuditAction.PAY, self.rentals.pay(renter_id, rental_id))

    def handover(self, user_id: int, rental_id: int, safe_point_id: int,
                 photos: Sequence[str], notes: str = "", code: Optional[str] = None) -> Rental:
        return self._log_rental(user_id, AuditAction.HANDOVER, self.rentals.handover(
            user_id, rental_id, safe_point_id, photos, notes, code))

    def return_item(self, renter_id: int, rental_id: int, safe_point_id: int,
                    photos: Sequence[str] = (), notes: str = "") -> Rental:
        return self._log_rental(renter_id, AuditAction.RETURN, self.rentals.return_item(
            renter_id, rental_id, safe_point_id, photos, notes))

    def inspect_return(self, owner_id: int, rental_id: int, intact: bool,
                       care_score: Optional[int] = None, claimed_amount: Optional[int] = None,
                       evidence: Sequence[str] = (), notes: str = "") -> Rental:
        return self._log_rental(owner_id, AuditAction.INSPECT, self.rentals.inspect_return(
            owner_id, rental_id, intact, care_score, claimed_amount, evidence, notes))

    def admin_resolve(self, admin_id: int, rental_id: int, approved: bool,
                      approved_amount: int = 0, note: str = "") -> Rental:
        return self._log_rental(admin_id, AuditAction.RESOLVE, self.disputes.admin_resolve(
            admin_id, rental_id, approved, approved_amount, note))

    def rate(self, user_id: int, rental_id: int, rating: int, comment: str = "") -> Rental:
        rental = self._log_rental(user_id, AuditAction.RATE,
                                  self.reviews.rate(user_id, rental_id, rating, comment))
        if rental.status is S.COMPLETED:
            self.referrals.reward_if_eligible(rental.renter_id)
            self.referrals.reward_if_eligible(rental.owner_id)
            self.badges.evaluate(rental.renter_id)
            self.badges.evaluate(rental.owner_id)
        return rental

    def cancel_rental(self, user_id: int, rental_id: int, reason: str = "") -> Rental:
        return self._freed(self._log_rental(
            user_id, AuditAction.CANCEL, self.rentals.cancel_rental(user_id, rental_id, reason)))

    def expire_overdue(self) -> List[int]:
        ids = self.rentals.expire_overdue()
        for item_id in dict.fromkeys(self.rentals.get_rental_for_system(r).item_id for r in ids):
            self.waitlist.on_period_freed(item_id)
        return ids

    def has_rated(self, user_id: int, rental_id: int) -> bool:
        """Whether ``user_id`` already left a review for this rental."""
        self.get_rental(user_id, rental_id)          # permission check
        with self.ctx.uow_factory() as uow:
            return any(r.reviewer_id == user_id for r in uow.reviews.list_for_rental(rental_id))

    def pending_disputes(self, admin_id: int) -> List[Rental]:
        """Rentals waiting for the arbiter (damage claims under review)."""
        from .services.common import get_admin
        with self.ctx.uow_factory() as uow:
            get_admin(uow, admin_id)
            return sorted(uow.rentals.list_by_statuses([S.UNDER_REVIEW]), key=lambda r: r.id)

    def get_rental(self, user_id: int, rental_id: int) -> Rental:
        return self.rentals.get_rental_for(user_id, rental_id)

    def list_rentals(self, user_id: int) -> List[Rental]:
        return self.rentals.list_rentals(user_id)

    # -- trust ----------------------------------------------------------------
    def update_trust(self, renter_id: int, owner_id: int, care_score: Optional[int] = None,
                     damage_confirmed: bool = False) -> Optional[TrustChange]:
        return self.trust.update_trust(renter_id, owner_id, care_score, damage_confirmed)

    def trust_summary(self, user_id: int) -> TrustSummary:
        return self.trust.summary(user_id)

    # =====================================================================
    # phase 2
    # =====================================================================
    # -- catalog extras ----------------------------------------------------
    def update_item(self, owner_id: int, item_id: int, **changes) -> Item:
        item = self.catalog.update_item(owner_id, item_id, **changes)
        self._log(owner_id, AuditAction.UPDATE, "item", item_id, ",".join(sorted(changes)))
        return item

    def my_items(self, owner_id: int) -> List[Item]:
        return self.catalog.my_items(owner_id)

    def category_tree(self) -> Dict[Optional[int], List[Category]]:
        return self.catalog.category_tree()

    def category_path(self, category_id: int) -> List[str]:
        return self.catalog.category_path(category_id)

    # -- search ---------------------------------------------------------------
    def advanced_search(self, user_id: int, filters: Optional[SearchFilters] = None,
                        **kwargs) -> Page:
        return self.search.search(user_id, filters or SearchFilters(**kwargs))

    def search_suggestions(self, user_id: int, prefix: str, limit: int = 5) -> List[str]:
        return self.search.suggestions(user_id, prefix, limit)

    def similar_items(self, user_id: int, item_id: int, limit: int = 5):
        return self.search.similar(user_id, item_id, limit)

    def popular_items(self, user_id: int, limit: int = 10):
        return self.search.popular(user_id, limit)

    def quote(self, user_id: int, item_id: int, start: date, end: date,
              insured: bool = False) -> pricing.Quote:
        return self.search.quote(user_id, item_id, start, end, insured=insured)

    # -- availability ---------------------------------------------------------
    def add_blackout(self, owner_id: int, item_id: int, start: date, end: date,
                     reason: str = "") -> Blackout:
        return self.availability.add_blackout(owner_id, item_id, start, end, reason)

    def remove_blackout(self, owner_id: int, blackout_id: int) -> None:
        self.availability.remove_blackout(owner_id, blackout_id)

    def item_calendar(self, item_id: int, start: date, days: int = 30) -> List[DayState]:
        return self.availability.calendar(item_id, start, days)

    def is_available(self, item_id: int, start: date, end: date) -> bool:
        return self.availability.is_available(item_id, start, end)

    def next_free_window(self, item_id: int, length_days: int) -> Optional[date]:
        return self.availability.next_free_window(item_id, length_days)

    # -- favorites ------------------------------------------------------------
    def add_favorite(self, user_id: int, item_id: int) -> Favorite:
        return self.favorites.add(user_id, item_id)

    def remove_favorite(self, user_id: int, item_id: int) -> None:
        self.favorites.remove(user_id, item_id)

    def toggle_favorite(self, user_id: int, item_id: int) -> bool:
        return self.favorites.toggle(user_id, item_id)

    def favorite_items(self, user_id: int) -> List[Item]:
        return self.favorites.list_items(user_id)

    # -- overdue / reminders (scheduler entry points) -----------------------
    def mark_overdue(self) -> List[int]:
        return self.overdue.mark_overdue()

    def send_reminders(self) -> Dict[str, List[int]]:
        return {"return": self.overdue.send_return_reminders(),
                "payment": self.overdue.send_payment_reminders()}

    def run_scheduled_jobs(self) -> Dict[str, List[int]]:
        """Everything a cron job should call periodically, in a safe order."""
        return {"expired": self.expire_overdue(), "overdue": self.mark_overdue(),
                **self.send_reminders(), "wanted_closed": self.wanted.expire_old(),
                "waitlist_cleaned": [self.waitlist.cleanup()]}

    def late_preview(self, user_id: int, rental_id: int, on: Optional[date] = None) -> LatePreview:
        return self.overdue.preview(user_id, rental_id, on)

    # -- handover code --------------------------------------------------------
    def handover_code(self, renter_id: int, rental_id: int) -> str:
        return self.codes.reveal(renter_id, rental_id)

    def regenerate_handover_code(self, renter_id: int, rental_id: int) -> str:
        return self.codes.regenerate(renter_id, rental_id)

    # -- extensions -----------------------------------------------------------
    def request_extension(self, renter_id: int, rental_id: int, new_end_date: date,
                          note: str = "") -> ExtensionRequest:
        ext = self.extensions.request(renter_id, rental_id, new_end_date, note)
        self._log(renter_id, AuditAction.EXTEND, "rental", rental_id, "requested")
        return ext

    def decide_extension(self, owner_id: int, extension_id: int, approve: bool) -> ExtensionRequest:
        ext = self.extensions.decide(owner_id, extension_id, approve)
        self._log(owner_id, AuditAction.EXTEND, "rental", ext.rental_id, ext.status.value)
        return ext

    def withdraw_extension(self, renter_id: int, extension_id: int) -> ExtensionRequest:
        return self.extensions.withdraw(renter_id, extension_id)

    def list_extensions(self, user_id: int, rental_id: int) -> List[ExtensionRequest]:
        return self.extensions.list_for(user_id, rental_id)

    # -- insurance / loss -----------------------------------------------------
    def insurance_quote(self, user_id: int, rental_id: int) -> dict:
        return self.insurance.quote(rental_id, user_id)

    def add_insurance(self, renter_id: int, rental_id: int) -> Rental:
        return self.insurance.add_insurance(renter_id, rental_id)

    def remove_insurance(self, renter_id: int, rental_id: int) -> Rental:
        return self.insurance.remove_insurance(renter_id, rental_id)

    def report_loss(self, user_id: int, rental_id: int, description: str,
                    evidence: Sequence[str] = (), police_report_no: str = "") -> LossReport:
        report = self.insurance.report_loss(user_id, rental_id, description, evidence,
                                            police_report_no)
        self._log(user_id, AuditAction.LOSS, "rental", rental_id, "reported")
        return report

    def resolve_loss(self, admin_id: int, rental_id: int, confirmed: bool,
                     note: str = "") -> LossReport:
        report = self.insurance.resolve_loss(admin_id, rental_id, confirmed, note)
        self._log(admin_id, AuditAction.LOSS, "rental", rental_id,
                  "confirmed" if confirmed else "rejected")
        return report

    # -- appeals --------------------------------------------------------------
    def file_appeal(self, user_id: int, rental_id: int, reason: str) -> Appeal:
        appeal = self.appeals.file_appeal(user_id, rental_id, reason)
        self._log(user_id, AuditAction.APPEAL, "rental", rental_id, "filed")
        return appeal

    def resolve_appeal(self, admin_id: int, appeal_id: int, overturn: bool,
                       adjusted_amount: int = 0, note: str = "") -> Appeal:
        appeal = self.appeals.resolve_appeal(admin_id, appeal_id, overturn, adjusted_amount, note)
        self._log(admin_id, AuditAction.APPEAL, "rental", appeal.rental_id, appeal.status.value)
        return appeal

    def pending_appeals(self, admin_id: int) -> List[Appeal]:
        return self.appeals.list_pending(admin_id)

    # -- referrals ------------------------------------------------------------
    def referral_code(self, user_id: int) -> str:
        return self.referrals.code_for(user_id)

    def register_with_referral(self, name: str, mobile: str, student_no: str,
                               university_id: int, referral_code: str) -> User:
        return self.referrals.register_with_code(name, mobile, student_no, university_id,
                                                 referral_code)

    def referral_stats(self, user_id: int) -> dict:
        return self.referrals.stats(user_id)

    # -- coupons --------------------------------------------------------------
    def create_coupon(self, admin_id: int, code: str, kind: CouponKind, value: int,
                      **options) -> Coupon:
        coupon = self.promotions.create_coupon(admin_id, code, kind, value, **options)
        self._log(admin_id, AuditAction.CREATE, "coupon", coupon.id, coupon.code)
        return coupon

    def set_coupon_active(self, admin_id: int, code: str, active: bool) -> Coupon:
        return self.promotions.set_active(admin_id, code, active)

    def apply_coupon(self, renter_id: int, rental_id: int, code: str) -> Rental:
        return self.promotions.apply(renter_id, rental_id, code)

    def remove_coupon(self, renter_id: int, rental_id: int) -> Rental:
        return self.promotions.remove(renter_id, rental_id)

    # -- messaging / inbox ----------------------------------------------------
    def send_message(self, sender_id: int, rental_id: int, body: str) -> Message:
        return self.messages.send(sender_id, rental_id, body)

    def message_thread(self, user_id: int, rental_id: int) -> List[Message]:
        return self.messages.thread(user_id, rental_id)

    def unread_messages(self, user_id: int) -> int:
        return self.messages.unread_count(user_id)

    def notifications(self, user_id: int, unread_only: bool = False) -> List[InboxEntry]:
        return self.inbox.list(user_id, unread_only)

    def mark_notification_read(self, user_id: int, entry_id: int) -> InboxEntry:
        return self.inbox.mark_read(user_id, entry_id)

    def mark_all_notifications_read(self, user_id: int) -> int:
        return self.inbox.mark_all_read(user_id)

    # -- moderation -----------------------------------------------------------
    def report_user(self, reporter_id: int, reported_id: int, reason: ReportReason,
                    details: str = "", rental_id: Optional[int] = None) -> UserReport:
        return self.moderation.report_user(reporter_id, reported_id, reason, details, rental_id)

    def open_reports(self, admin_id: int) -> List[UserReport]:
        return self.moderation.open_reports(admin_id)

    def close_report(self, admin_id: int, report_id: int, actioned: bool,
                     note: str = "") -> UserReport:
        return self.moderation.close_report(admin_id, report_id, actioned, note)

    def suspend_user(self, admin_id: int, user_id: int, reason: str) -> User:
        user = self.moderation.suspend(admin_id, user_id, reason)
        self._log(admin_id, AuditAction.SUSPEND, "user", user_id, reason)
        return user

    def unsuspend_user(self, admin_id: int, user_id: int) -> User:
        user = self.moderation.unsuspend(admin_id, user_id)
        self._log(admin_id, AuditAction.SUSPEND, "user", user_id, "lifted")
        return user

    def block_user(self, blocker_id: int, blocked_id: int) -> Block:
        return self.moderation.block(blocker_id, blocked_id)

    def unblock_user(self, blocker_id: int, blocked_id: int) -> None:
        self.moderation.unblock(blocker_id, blocked_id)

    # -- money / reports ------------------------------------------------------
    def wallet_summary(self, user_id: int) -> WalletSummary:
        return self.wallet.summary(user_id)

    def wallet_history(self, user_id: int) -> List[Payment]:
        return self.wallet.history(user_id)

    def dashboard(self, admin_id: int, university_id: Optional[int] = None) -> Dashboard:
        return self.analytics.dashboard(admin_id, university_id)

    def owner_stats(self, user_id: int) -> OwnerStats:
        return self.analytics.owner_stats(user_id)

    def funnel(self, admin_id: int) -> Dict[str, int]:
        return self.analytics.funnel(admin_id)

    def rental_history(self, user_id: int, rental_id: int):
        return self.audit.rental_history(user_id, rental_id)

    def export_rentals_csv(self, admin_id: int) -> str:
        return self.exports.rentals_csv(admin_id)

    def export_payments_csv(self, admin_id: int) -> str:
        return self.exports.payments_csv(admin_id)

    def export_my_data(self, user_id: int) -> str:
        return self.exports.my_data(user_id)


    # =====================================================================
    # phase 3
    # =====================================================================
    # -- item page ----------------------------------------------------------
    def view_item(self, user_id: int, item_id: int) -> Dict[str, Any]:
        """Everything an item page needs, in one call (also records the view)."""
        item = self.catalog.get_item(item_id)
        self.views.record(user_id, item_id)
        owner = self.public_profile(user_id, item.owner_id) if user_id != item.owner_id \
            else None
        return {
            "item": item,
            "owner": owner,
            "questions": self.questions.list_for_item(user_id, item_id),
            "is_favorite": self.favorites.is_favorite(user_id, item_id),
            "favorites": self.favorites.popularity(item_id),
            "views": self.views.view_count(item_id),
            "waitlist_position": self.waitlist.position(user_id, item_id),
            "category_path": self.category_path(item.category_id) if item.category_id else [],
        }

    # -- Q&A ------------------------------------------------------------------
    def ask_question(self, user_id: int, item_id: int, body: str) -> Question:
        return self.questions.ask(user_id, item_id, body)

    def answer_question(self, owner_id: int, question_id: int, answer: str) -> Question:
        q = self.questions.answer(owner_id, question_id, answer)
        self.badges.evaluate(owner_id)
        return q

    def hide_question(self, user_id: int, question_id: int) -> Question:
        return self.questions.hide(user_id, question_id)

    def delete_question(self, user_id: int, question_id: int) -> None:
        self.questions.delete_own(user_id, question_id)

    def item_questions(self, viewer_id: int, item_id: int) -> List[Question]:
        return self.questions.list_for_item(viewer_id, item_id)

    def unanswered_questions(self, owner_id: int) -> List[Question]:
        return self.questions.unanswered_for_owner(owner_id)

    # -- wanted board -------------------------------------------------------------
    def post_wanted(self, user_id: int, title: str, description: str = "",
                    max_daily_price: Optional[int] = None, needed_from: Optional[date] = None,
                    needed_to: Optional[date] = None) -> WantedAd:
        return self.wanted.post(user_id, title, description, max_daily_price, needed_from,
                                needed_to)

    def wanted_board(self, user_id: int, query: str = "") -> List[WantedAd]:
        return self.wanted.board(user_id, query)

    def my_wanted(self, user_id: int) -> List[WantedAd]:
        return self.wanted.my_ads(user_id)

    def close_wanted(self, user_id: int, wanted_id: int, fulfilled: bool = False) -> WantedAd:
        ad = self.wanted.close(user_id, wanted_id, fulfilled)
        if fulfilled:
            self.badges.evaluate(user_id)
        return ad

    def offer_for_wanted(self, owner_id: int, wanted_id: int, item_id: int) -> WantedAd:
        return self.wanted.offer_item(owner_id, wanted_id, item_id)

    def wanted_offers(self, user_id: int, wanted_id: int) -> List[Item]:
        return self.wanted.offers(user_id, wanted_id)

    def wanted_matches(self, user_id: int, wanted_id: int) -> List[Item]:
        return self.wanted.matches(user_id, wanted_id)

    # -- saved searches ---------------------------------------------------------
    def save_search(self, user_id: int, name: str, **criteria) -> SavedSearch:
        return self.saved_searches.save(user_id, name, **criteria)

    def saved_search_list(self, user_id: int) -> List[SavedSearch]:
        return self.saved_searches.list(user_id)

    def delete_saved_search(self, user_id: int, saved_id: int) -> None:
        self.saved_searches.delete(user_id, saved_id)

    def set_saved_search_alerts(self, user_id: int, saved_id: int, enabled: bool) -> SavedSearch:
        return self.saved_searches.set_alerts(user_id, saved_id, enabled)

    def run_saved_search(self, user_id: int, saved_id: int, page: int = 1) -> Page:
        return self.saved_searches.run(user_id, saved_id, page)

    # -- waitlist ---------------------------------------------------------------
    def join_waitlist(self, user_id: int, item_id: int, start: date, end: date) -> WaitlistEntry:
        return self.waitlist.join(user_id, item_id, start, end)

    def leave_waitlist(self, user_id: int, item_id: int) -> None:
        self.waitlist.leave(user_id, item_id)

    def my_waitlist(self, user_id: int) -> List[WaitlistEntry]:
        return self.waitlist.my_entries(user_id)

    def item_waitlist(self, owner_id: int, item_id: int) -> List[WaitlistEntry]:
        return self.waitlist.queue_for_owner(owner_id, item_id)

    # -- support ----------------------------------------------------------------
    def open_ticket(self, user_id: int, subject: str, body: str,
                    category: TicketCategory = TicketCategory.OTHER,
                    rental_id: Optional[int] = None, priority: int = 2) -> SupportTicket:
        return self.support.open_ticket(user_id, subject, body, category, rental_id, priority)

    def reply_ticket(self, user_id: int, ticket_id: int, body: str) -> TicketMessage:
        return self.support.reply(user_id, ticket_id, body)

    def close_ticket(self, user_id: int, ticket_id: int) -> SupportTicket:
        return self.support.close(user_id, ticket_id)

    def rate_ticket(self, user_id: int, ticket_id: int, satisfaction: int) -> SupportTicket:
        return self.support.rate(user_id, ticket_id, satisfaction)

    def assign_ticket(self, admin_id: int, ticket_id: int, assignee_id: int) -> SupportTicket:
        return self.support.assign(admin_id, ticket_id, assignee_id)

    def my_tickets(self, user_id: int) -> List[SupportTicket]:
        return self.support.my_tickets(user_id)

    def ticket_thread(self, user_id: int, ticket_id: int) -> List[TicketMessage]:
        return self.support.thread(user_id, ticket_id)

    def support_queue(self, admin_id: int, mine_only: bool = False) -> List[SupportTicket]:
        return self.support.queue(admin_id, mine_only)

    def support_stats(self, admin_id: int) -> SupportStats:
        return self.support.stats(admin_id)

    # -- badges / leaderboard / impact --------------------------------------------
    def badges_of(self, user_id: int) -> List[BadgeView]:
        return self.badges.all_with_progress(user_id)

    def evaluate_badges(self, user_id: int) -> List[str]:
        return self.badges.evaluate(user_id)

    def leaderboard_lenders(self, viewer_id: int, limit: int = 10) -> List[LeaderboardRow]:
        return self.leaderboard.top_lenders(viewer_id, limit)

    def leaderboard_rated(self, viewer_id: int, min_reviews: int = 3,
                          limit: int = 10) -> List[LeaderboardRow]:
        return self.leaderboard.top_rated(viewer_id, min_reviews, limit)

    def leaderboard_trusted(self, viewer_id: int, limit: int = 10) -> List[LeaderboardRow]:
        return self.leaderboard.most_trusted(viewer_id, limit)

    def university_ranking(self) -> List[UniversityRow]:
        return self.leaderboard.universities()

    def my_impact(self, user_id: int) -> Impact:
        return self.impact.personal(user_id)

    def platform_impact(self, admin_id: int, university_id: Optional[int] = None) -> Impact:
        return self.impact.platform(admin_id, university_id)

    # -- pricing --------------------------------------------------------------
    def suggest_price(self, value: int, category_id: Optional[int] = None,
                      condition: ItemCondition = ItemCondition.GOOD,
                      title: str = "") -> PriceSuggestion:
        return self.prices.suggest(value, category_id, condition, title)

    def check_item_price(self, owner_id: int, item_id: int) -> PriceCheck:
        return self.prices.check_item(owner_id, item_id)

    # -- views ----------------------------------------------------------------
    def recently_viewed(self, user_id: int, limit: Optional[int] = None) -> List[Item]:
        return self.views.recently_viewed(user_id, limit)

    def clear_view_history(self, user_id: int) -> int:
        return self.views.clear_history(user_id)

    def trending_items(self, user_id: int, days: int = 7, limit: int = 10):
        return self.views.trending(user_id, days, limit)

    def item_insights(self, owner_id: int) -> List[ItemInsight]:
        return self.views.owner_insights(owner_id)

    # -- notification preferences -------------------------------------------------
    def mute_notifications(self, user_id: int, kind: NotificationKind) -> List[NotificationKind]:
        self.preferences.mute(user_id, kind)
        return self.preferences.muted_kinds(user_id)

    def unmute_notifications(self, user_id: int, kind: NotificationKind) -> List[NotificationKind]:
        self.preferences.unmute(user_id, kind)
        return self.preferences.muted_kinds(user_id)

    def muted_notifications(self, user_id: int) -> List[NotificationKind]:
        return self.preferences.muted_kinds(user_id)

    # -- calendar -------------------------------------------------------------
    def rental_calendar_ics(self, user_id: int, rental_id: int) -> str:
        return self.calendar.rental_ics(user_id, rental_id)

    def my_calendar_ics(self, user_id: int) -> str:
        return self.calendar.my_calendar(user_id)

    # -- personal dashboard ---------------------------------------------------------
    def home(self, user_id: int) -> Dict[str, Any]:
        """Summary for the logged-in user's home screen."""
        rentals = self.list_rentals(user_id)
        return {
            "trust": self.trust_summary(user_id),
            "unread_notifications": len(self.notifications(user_id, unread_only=True)),
            "unread_messages": self.unread_messages(user_id),
            "open_as_renter": sum(1 for r in rentals if r.renter_id == user_id and r.status.is_open),
            "open_as_owner": sum(1 for r in rentals if r.owner_id == user_id and r.status.is_open),
            "pending_requests": sum(1 for r in rentals
                                    if r.owner_id == user_id and r.status is S.SUBMITTED),
            "unanswered_questions": len(self.unanswered_questions(user_id)),
            "badges": sum(1 for b in self.badges_of(user_id) if b.earned),
            "impact": self.my_impact(user_id),
        }
