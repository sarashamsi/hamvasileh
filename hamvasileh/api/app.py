"""JSON REST API over the ``Platform`` facade.

Every handler is a thin adapter: parse the request, call one ``Platform``
method with the *session's* user id, wrap the result. Business errors are
mapped to HTTP statuses as documented in the README.
"""
from __future__ import annotations

import logging
import traceback
from typing import Any, Dict, Optional, Type

from .. import exceptions as ex
from ..app import Platform
from ..domain.enums import (ItemCondition, NotificationKind, ReportReason, SortOrder,
                            TicketCategory)
from ..services.search import SearchFilters
from .auth import TokenStore, bearer_token
from .routing import Request, Response, Router, created, ok, text

log = logging.getLogger("hamvasileh.api")

# most specific classes first (subclasses before their parents)
ERROR_STATUS: Dict[Type[Exception], int] = {
    ex.NotFoundError: 404,
    ex.SuspendedError: 403,
    ex.BlockedError: 403,
    ex.CouponError: 422,
    ex.HandoverCodeError: 422,
    ex.AppealError: 409,
    ex.ValidationError: 422,
    ex.DuplicateError: 409,
    ex.PermissionDeniedError: 403,
    ex.NotVerifiedError: 403,
    ex.InvalidStateError: 409,
    ex.DateConflictError: 409,
    ex.TrustLevelError: 422,
    ex.SafePointError: 422,
    ex.PaymentFailedError: 402,
    ex.RateLimitError: 429,
}


def status_for(error: Exception) -> int:
    for cls, status in ERROR_STATUS.items():
        if isinstance(error, cls):
            return status
    return 400 if isinstance(error, ex.PlatformError) else 500


def error_response(status: int, message: str, code: str = "") -> Response:
    return Response(status, {"ok": False, "error": {"code": code or str(status),
                                                    "message": message}})


def _enum(enum_cls, value: Optional[str], default=None):
    if value is None:
        return default
    try:
        return enum_cls(value)
    except ValueError:
        allowed = ", ".join(e.value for e in enum_cls)
        raise ex.ValidationError(f"مقدار «{value}» نامعتبر است؛ مقادیر مجاز: {allowed}")


class ApiApp:
    def __init__(self, platform: Platform, tokens: Optional[TokenStore] = None) -> None:
        self.p = platform
        self.tokens = tokens or TokenStore(platform.ctx.clock)
        self.router = Router()
        self._register()

    # ------------------------------------------------------------------
    # dispatch
    # ------------------------------------------------------------------
    def handle(self, method: str, target: str, headers: Optional[Dict[str, str]] = None,
               body: bytes = b"") -> Response:
        try:
            req = Request.build(method, target, headers, body)
            if req.method == "OPTIONS":
                return Response(204)
            route, params, path_exists = self.router.match(req.method, req.path)
            if route is None:
                if path_exists:
                    return error_response(405, "این متد برای این مسیر پشتیبانی نمی‌شود.",
                                          "method_not_allowed")
                return error_response(404, "مسیر پیدا نشد.", "not_found")
            req.params = params
            req.token = bearer_token(req.headers)
            session = self.tokens.resolve(req.token)
            req.user_id = session.user_id if session else None
            if route.auth and req.user_id is None:
                return error_response(401, "ابتدا وارد حساب کاربری شوید.", "unauthorized")
            return route.handler(req)
        except ex.PlatformError as err:
            return error_response(status_for(err), str(err), type(err).__name__)
        except Exception:  # noqa: BLE001 - never leak a traceback to clients
            log.error("unhandled API error\n%s", traceback.format_exc())
            return error_response(500, "خطای داخلی سرور.", "internal_error")

    # ------------------------------------------------------------------
    # route table
    # ------------------------------------------------------------------
    def _register(self) -> None:
        r = self.router.add
        # public
        r("GET", "/api/health", self.health, auth=False)
        r("GET", "/api/routes", self.routes, auth=False)
        r("GET", "/api/stats/public", self.public_stats, auth=False)
        r("POST", "/api/auth/login", self.login, auth=False)
        r("GET", "/api/price-suggestion", self.price_suggestion, auth=False)
        r("GET", "/api/badges/catalog", self.badge_catalog, auth=False)
        # session
        r("POST", "/api/auth/logout", self.logout)
        r("GET", "/api/me", self.me)
        r("GET", "/api/me/trust", self.my_trust)
        r("GET", "/api/me/wallet", self.my_wallet)
        r("GET", "/api/me/badges", self.my_badges)
        r("GET", "/api/me/impact", self.my_impact)
        r("GET", "/api/me/items", self.my_items)
        r("GET", "/api/me/insights", self.my_insights)
        r("GET", "/api/me/recently-viewed", self.recently_viewed)
        r("GET", "/api/me/calendar.ics", self.my_calendar)
        r("GET", "/api/me/export", self.my_export)
        r("GET", "/api/me/muted", self.muted)
        r("POST", "/api/me/muted", self.mute)
        r("DELETE", "/api/me/muted/{kind}", self.unmute)
        r("GET", "/api/users/{user_id:int}", self.profile)
        # catalog
        r("GET", "/api/categories", self.categories)
        r("GET", "/api/safe-points", self.safe_points)
        r("GET", "/api/items", self.search_items)
        r("POST", "/api/items", self.add_item)
        r("GET", "/api/items/trending", self.trending)
        r("GET", "/api/items/suggest", self.suggest)
        r("GET", "/api/items/{item_id:int}", self.item_page)
        r("PATCH", "/api/items/{item_id:int}", self.update_item)
        r("POST", "/api/items/{item_id:int}/listed", self.set_listed)
        r("GET", "/api/items/{item_id:int}/calendar", self.item_calendar)
        r("GET", "/api/items/{item_id:int}/quote", self.quote)
        r("GET", "/api/items/{item_id:int}/similar", self.similar)
        r("GET", "/api/items/{item_id:int}/price-check", self.price_check)
        r("POST", "/api/items/{item_id:int}/favorite", self.toggle_favorite)
        r("GET", "/api/favorites", self.favorites)
        r("GET", "/api/items/{item_id:int}/questions", self.item_questions)
        r("POST", "/api/items/{item_id:int}/questions", self.ask)
        r("POST", "/api/questions/{question_id:int}/answer", self.answer)
        r("POST", "/api/items/{item_id:int}/waitlist", self.join_waitlist)
        r("DELETE", "/api/items/{item_id:int}/waitlist", self.leave_waitlist)
        r("GET", "/api/waitlist", self.my_waitlist)
        # rentals
        r("GET", "/api/rentals", self.rentals)
        r("POST", "/api/rentals", self.request_rental)
        r("GET", "/api/rentals/{rental_id:int}", self.rental)
        r("POST", "/api/rentals/{rental_id:int}/decide", self.decide)
        r("POST", "/api/rentals/{rental_id:int}/pay", self.pay)
        r("POST", "/api/rentals/{rental_id:int}/cancel", self.cancel)
        r("POST", "/api/rentals/{rental_id:int}/handover", self.handover)
        r("POST", "/api/rentals/{rental_id:int}/return", self.return_item)
        r("POST", "/api/rentals/{rental_id:int}/inspect", self.inspect)
        r("POST", "/api/rentals/{rental_id:int}/rate", self.rate)
        r("GET", "/api/rentals/{rental_id:int}/messages", self.thread)
        r("POST", "/api/rentals/{rental_id:int}/messages", self.send_message)
        r("GET", "/api/rentals/{rental_id:int}/history", self.rental_history)
        r("GET", "/api/rentals/{rental_id:int}/calendar.ics", self.rental_calendar)
        # inbox
        r("GET", "/api/notifications", self.notifications)
        r("POST", "/api/notifications/read-all", self.read_all)
        r("POST", "/api/notifications/{entry_id:int}/read", self.read_one)
        # community
        r("GET", "/api/wanted", self.wanted_board)
        r("POST", "/api/wanted", self.post_wanted)
        r("GET", "/api/wanted/mine", self.my_wanted)
        r("POST", "/api/wanted/{wanted_id:int}/offer", self.offer)
        r("POST", "/api/wanted/{wanted_id:int}/close", self.close_wanted)
        r("GET", "/api/wanted/{wanted_id:int}/matches", self.wanted_matches)
        r("GET", "/api/saved-searches", self.saved_searches)
        r("POST", "/api/saved-searches", self.save_search)
        r("DELETE", "/api/saved-searches/{saved_id:int}", self.delete_search)
        r("GET", "/api/saved-searches/{saved_id:int}/results", self.run_search)
        r("GET", "/api/leaderboard", self.leaderboard)
        r("POST", "/api/reports", self.report_user)
        r("POST", "/api/blocks/{user_id:int}", self.block)
        r("DELETE", "/api/blocks/{user_id:int}", self.unblock)
        # support
        r("GET", "/api/tickets", self.tickets)
        r("POST", "/api/tickets", self.open_ticket)
        r("GET", "/api/tickets/{ticket_id:int}", self.ticket)
        r("POST", "/api/tickets/{ticket_id:int}/reply", self.reply_ticket)
        r("POST", "/api/tickets/{ticket_id:int}/close", self.close_ticket)
        r("POST", "/api/tickets/{ticket_id:int}/rate", self.rate_ticket)
        # admin
        r("GET", "/api/admin/dashboard", self.admin_dashboard)
        r("GET", "/api/admin/funnel", self.admin_funnel)
        r("GET", "/api/admin/support", self.admin_support)
        r("GET", "/api/admin/reports", self.admin_reports)
        r("GET", "/api/admin/impact", self.admin_impact)
        r("POST", "/api/admin/users/{user_id:int}/suspend", self.admin_suspend)
        r("POST", "/api/admin/rentals/{rental_id:int}/resolve", self.admin_resolve)
        r("GET", "/api/admin/export/{what}", self.admin_export)

    # ------------------------------------------------------------------
    # public
    # ------------------------------------------------------------------
    def health(self, req: Request) -> Response:
        """Liveness probe."""
        return ok({"status": "up", "time": self.p.ctx.clock.now()})

    def routes(self, req: Request) -> Response:
        """Self-describing route list."""
        return ok(self.router.describe())

    def public_stats(self, req: Request) -> Response:
        """Headline numbers (no personal data)."""
        imp = self.p.impact.public_total()
        return ok({"rentals": imp.rentals, "shared_days": imp.shared_days,
                   "money_saved": imp.money_saved, "co2_kg": imp.co2_kg,
                   "universities": len(self.p.university_ranking())})

    def login(self, req: Request) -> Response:
        """Mock login by mobile number -> bearer token."""
        user = self.p.login(req.str("mobile", required=True))
        session = self.tokens.issue(user.id)
        return ok({"token": session.token, "expires_at": session.expires_at,
                   "user": {"id": user.id, "name": user.name, "is_admin": user.is_admin}})

    def price_suggestion(self, req: Request) -> Response:
        """Fair daily price / deposit for a value and condition."""
        return ok(self.p.suggest_price(
            req.int("value", required=True, from_query=True),
            req.int("category_id", from_query=True),
            _enum(ItemCondition, req.str("condition", from_query=True), ItemCondition.GOOD),
            req.str("title", "", from_query=True)))

    def badge_catalog(self, req: Request) -> Response:
        return ok(self.p.badges.catalog())

    # ------------------------------------------------------------------
    # me
    # ------------------------------------------------------------------
    def logout(self, req: Request) -> Response:
        self.tokens.revoke(req.token or "")
        return ok()

    def me(self, req: Request) -> Response:
        return ok(self.p.home(req.user_id))

    def my_trust(self, req: Request) -> Response:
        return ok(self.p.trust_summary(req.user_id))

    def my_wallet(self, req: Request) -> Response:
        return ok({"summary": self.p.wallet_summary(req.user_id),
                   "history": self.p.wallet_history(req.user_id)})

    def my_badges(self, req: Request) -> Response:
        return ok(self.p.badges_of(req.user_id))

    def my_impact(self, req: Request) -> Response:
        imp = self.p.my_impact(req.user_id)
        return ok({**{k: getattr(imp, k) for k in ("rentals", "shared_days", "money_saved",
                                                   "co2_kg", "items_reused")},
                   "trees_equivalent": imp.trees_equivalent})

    def my_items(self, req: Request) -> Response:
        return ok(self.p.my_items(req.user_id))

    def my_insights(self, req: Request) -> Response:
        return ok(self.p.item_insights(req.user_id))

    def recently_viewed(self, req: Request) -> Response:
        return ok(self.p.recently_viewed(req.user_id, req.int("limit", from_query=True)))

    def my_calendar(self, req: Request) -> Response:
        return text(self.p.my_calendar_ics(req.user_id), "text/calendar; charset=utf-8",
                    "hamvasileh.ics")

    def my_export(self, req: Request) -> Response:
        return text(self.p.export_my_data(req.user_id), "application/json; charset=utf-8",
                    "my-data.json")

    def muted(self, req: Request) -> Response:
        return ok([k.value for k in self.p.muted_notifications(req.user_id)])

    def mute(self, req: Request) -> Response:
        kind = _enum(NotificationKind, req.str("kind", required=True))
        return ok([k.value for k in self.p.mute_notifications(req.user_id, kind)])

    def unmute(self, req: Request) -> Response:
        kind = _enum(NotificationKind, req.params["kind"])
        return ok([k.value for k in self.p.unmute_notifications(req.user_id, kind)])

    def profile(self, req: Request) -> Response:
        return ok(self.p.public_profile(req.user_id, req.params["user_id"]))

    # ------------------------------------------------------------------
    # catalog
    # ------------------------------------------------------------------
    def categories(self, req: Request) -> Response:
        return ok(self.p.catalog.list_categories())

    def safe_points(self, req: Request) -> Response:
        user = self.p.get_user(req.user_id)
        return ok(self.p.list_safe_points(user.university_id) if user.university_id else [])

    def search_items(self, req: Request) -> Response:
        q = lambda name: req.int(name, from_query=True)  # noqa: E731
        page = self.p.advanced_search(req.user_id, SearchFilters(
            query=req.str("q", "", from_query=True), category_id=q("category_id"),
            min_price=q("min_price"), max_price=q("max_price"),
            free_only=req.bool("free", from_query=True), max_deposit=q("max_deposit"),
            available_from=req.date("from", from_query=True),
            available_to=req.date("to", from_query=True),
            include_locked=req.bool("include_locked", from_query=True),
            sort=_enum(SortOrder, req.str("sort", from_query=True), SortOrder.NEWEST),
            page=q("page") or 1, per_page=q("per_page") or 20))
        return ok({"items": page.items, "page": page.page, "pages": page.pages,
                   "total": page.total, "has_next": page.has_next})

    def add_item(self, req: Request) -> Response:
        item = self.p.add_item(
            req.user_id, req.str("title", required=True),
            req.int("daily_price", required=True), req.int("deposit_amount", 0),
            req.int("value", required=True), req.int("category_id"),
            req.str("description", ""), req.list("images"), req.body.get("attributes"),
            _enum(ItemCondition, req.str("condition"), ItemCondition.GOOD),
            req.str("location_note", ""))
        return created(item)

    def trending(self, req: Request) -> Response:
        return ok(self.p.trending_items(req.user_id, req.int("days", 7, from_query=True)))

    def suggest(self, req: Request) -> Response:
        return ok(self.p.search_suggestions(req.user_id, req.str("q", "", from_query=True)))

    def item_page(self, req: Request) -> Response:
        return ok(self.p.view_item(req.user_id, req.params["item_id"]))

    def update_item(self, req: Request) -> Response:
        changes = dict(req.body)
        if "condition" in changes:
            changes["condition"] = _enum(ItemCondition, changes["condition"])
        return ok(self.p.update_item(req.user_id, req.params["item_id"], **changes))

    def set_listed(self, req: Request) -> Response:
        return ok(self.p.set_item_listed(req.user_id, req.params["item_id"],
                                         req.bool("listed", True)))

    def item_calendar(self, req: Request) -> Response:
        start = req.date("start", self.p.ctx.clock.today(), from_query=True)
        return ok(self.p.item_calendar(req.params["item_id"], start,
                                       req.int("days", 30, from_query=True)))

    def quote(self, req: Request) -> Response:
        return ok(self.p.quote(req.user_id, req.params["item_id"],
                               req.date("start", required=True, from_query=True),
                               req.date("end", required=True, from_query=True),
                               insured=req.bool("insured", from_query=True)))

    def similar(self, req: Request) -> Response:
        return ok(self.p.similar_items(req.user_id, req.params["item_id"]))

    def price_check(self, req: Request) -> Response:
        return ok(self.p.check_item_price(req.user_id, req.params["item_id"]))

    def toggle_favorite(self, req: Request) -> Response:
        return ok({"favorite": self.p.toggle_favorite(req.user_id, req.params["item_id"])})

    def favorites(self, req: Request) -> Response:
        return ok(self.p.favorite_items(req.user_id))

    def item_questions(self, req: Request) -> Response:
        return ok(self.p.item_questions(req.user_id, req.params["item_id"]))

    def ask(self, req: Request) -> Response:
        return created(self.p.ask_question(req.user_id, req.params["item_id"],
                                           req.str("body", required=True)))

    def answer(self, req: Request) -> Response:
        return ok(self.p.answer_question(req.user_id, req.params["question_id"],
                                         req.str("answer", required=True)))

    def join_waitlist(self, req: Request) -> Response:
        return created(self.p.join_waitlist(req.user_id, req.params["item_id"],
                                            req.date("start", required=True),
                                            req.date("end", required=True)))

    def leave_waitlist(self, req: Request) -> Response:
        self.p.leave_waitlist(req.user_id, req.params["item_id"])
        return ok()

    def my_waitlist(self, req: Request) -> Response:
        return ok(self.p.my_waitlist(req.user_id))

    # ------------------------------------------------------------------
    # rentals
    # ------------------------------------------------------------------
    def rentals(self, req: Request) -> Response:
        role = req.str("role", from_query=True)
        rows = self.p.list_rentals(req.user_id)
        if role == "renter":
            rows = [r for r in rows if r.renter_id == req.user_id]
        elif role == "owner":
            rows = [r for r in rows if r.owner_id == req.user_id]
        return ok(sorted(rows, key=lambda r: r.id, reverse=True))

    def request_rental(self, req: Request) -> Response:
        return created(self.p.request_rental(req.user_id, req.int("item_id", required=True),
                                             req.date("start", required=True),
                                             req.date("end", required=True),
                                             req.str("message", "")))

    def rental(self, req: Request) -> Response:
        return ok(self.p.get_rental(req.user_id, req.params["rental_id"]))

    def decide(self, req: Request) -> Response:
        return ok(self.p.decide_request(req.user_id, req.params["rental_id"],
                                        req.bool("approve"), req.int("safe_point_id"),
                                        req.str("reason", "")))

    def pay(self, req: Request) -> Response:
        return ok(self.p.pay(req.user_id, req.params["rental_id"]))

    def cancel(self, req: Request) -> Response:
        return ok(self.p.cancel_rental(req.user_id, req.params["rental_id"],
                                       req.str("reason", "")))

    def handover(self, req: Request) -> Response:
        return ok(self.p.handover(req.user_id, req.params["rental_id"],
                                  req.int("safe_point_id", required=True), req.list("photos"),
                                  req.str("notes", ""), req.str("code")))

    def return_item(self, req: Request) -> Response:
        return ok(self.p.return_item(req.user_id, req.params["rental_id"],
                                     req.int("safe_point_id", required=True), req.list("photos"),
                                     req.str("notes", "")))

    def inspect(self, req: Request) -> Response:
        return ok(self.p.inspect_return(req.user_id, req.params["rental_id"],
                                        req.bool("intact", True), req.int("care_score"),
                                        req.int("claimed_amount"), req.list("evidence"),
                                        req.str("notes", "")))

    def rate(self, req: Request) -> Response:
        return ok(self.p.rate(req.user_id, req.params["rental_id"],
                              req.int("rating", required=True), req.str("comment", "")))

    def thread(self, req: Request) -> Response:
        return ok(self.p.message_thread(req.user_id, req.params["rental_id"]))

    def send_message(self, req: Request) -> Response:
        return created(self.p.send_message(req.user_id, req.params["rental_id"],
                                           req.str("body", required=True)))

    def rental_history(self, req: Request) -> Response:
        return ok(self.p.rental_history(req.user_id, req.params["rental_id"]))

    def rental_calendar(self, req: Request) -> Response:
        rid = req.params["rental_id"]
        return text(self.p.rental_calendar_ics(req.user_id, rid), "text/calendar; charset=utf-8",
                    f"rental-{rid}.ics")

    # ------------------------------------------------------------------
    # inbox
    # ------------------------------------------------------------------
    def notifications(self, req: Request) -> Response:
        return ok(self.p.notifications(req.user_id, req.bool("unread", from_query=True)))

    def read_all(self, req: Request) -> Response:
        return ok({"marked": self.p.mark_all_notifications_read(req.user_id)})

    def read_one(self, req: Request) -> Response:
        return ok(self.p.mark_notification_read(req.user_id, req.params["entry_id"]))

    # ------------------------------------------------------------------
    # community
    # ------------------------------------------------------------------
    def wanted_board(self, req: Request) -> Response:
        return ok(self.p.wanted_board(req.user_id, req.str("q", "", from_query=True)))

    def post_wanted(self, req: Request) -> Response:
        return created(self.p.post_wanted(req.user_id, req.str("title", required=True),
                                          req.str("description", ""),
                                          req.int("max_daily_price"), req.date("needed_from"),
                                          req.date("needed_to")))

    def my_wanted(self, req: Request) -> Response:
        return ok(self.p.my_wanted(req.user_id))

    def offer(self, req: Request) -> Response:
        return ok(self.p.offer_for_wanted(req.user_id, req.params["wanted_id"],
                                          req.int("item_id", required=True)))

    def close_wanted(self, req: Request) -> Response:
        return ok(self.p.close_wanted(req.user_id, req.params["wanted_id"],
                                      req.bool("fulfilled")))

    def wanted_matches(self, req: Request) -> Response:
        return ok(self.p.wanted_matches(req.user_id, req.params["wanted_id"]))

    def saved_searches(self, req: Request) -> Response:
        return ok(self.p.saved_search_list(req.user_id))

    def save_search(self, req: Request) -> Response:
        return created(self.p.save_search(
            req.user_id, req.str("name", required=True), query=req.str("query", ""),
            category_id=req.int("category_id"), max_price=req.int("max_price"),
            free_only=req.bool("free_only"), alerts=req.bool("alerts", True)))

    def delete_search(self, req: Request) -> Response:
        self.p.delete_saved_search(req.user_id, req.params["saved_id"])
        return ok()

    def run_search(self, req: Request) -> Response:
        page = self.p.run_saved_search(req.user_id, req.params["saved_id"],
                                       req.int("page", 1, from_query=True))
        return ok({"items": page.items, "page": page.page, "pages": page.pages,
                   "total": page.total})

    def leaderboard(self, req: Request) -> Response:
        kind = req.str("kind", "lenders", from_query=True)
        boards = {"lenders": lambda: self.p.leaderboard_lenders(req.user_id),
                  "rated": lambda: self.p.leaderboard_rated(req.user_id, 1),
                  "trusted": lambda: self.p.leaderboard_trusted(req.user_id),
                  "universities": self.p.university_ranking}
        if kind not in boards:
            raise ex.ValidationError("نوع جدول امتیاز نامعتبر است.")
        return ok(boards[kind]())

    def report_user(self, req: Request) -> Response:
        return created(self.p.report_user(req.user_id, req.int("user_id", required=True),
                                          _enum(ReportReason, req.str("reason", "other")),
                                          req.str("details", ""), req.int("rental_id")))

    def block(self, req: Request) -> Response:
        return created(self.p.block_user(req.user_id, req.params["user_id"]))

    def unblock(self, req: Request) -> Response:
        self.p.unblock_user(req.user_id, req.params["user_id"])
        return ok()

    # ------------------------------------------------------------------
    # support
    # ------------------------------------------------------------------
    def tickets(self, req: Request) -> Response:
        return ok(self.p.my_tickets(req.user_id))

    def open_ticket(self, req: Request) -> Response:
        return created(self.p.open_ticket(
            req.user_id, req.str("subject", required=True), req.str("body", required=True),
            _enum(TicketCategory, req.str("category"), TicketCategory.OTHER),
            req.int("rental_id"), req.int("priority", 2)))

    def ticket(self, req: Request) -> Response:
        return ok(self.p.ticket_thread(req.user_id, req.params["ticket_id"]))

    def reply_ticket(self, req: Request) -> Response:
        return created(self.p.reply_ticket(req.user_id, req.params["ticket_id"],
                                           req.str("body", required=True)))

    def close_ticket(self, req: Request) -> Response:
        return ok(self.p.close_ticket(req.user_id, req.params["ticket_id"]))

    def rate_ticket(self, req: Request) -> Response:
        return ok(self.p.rate_ticket(req.user_id, req.params["ticket_id"],
                                     req.int("satisfaction", required=True)))

    # ------------------------------------------------------------------
    # admin (services enforce the admin role themselves)
    # ------------------------------------------------------------------
    def admin_dashboard(self, req: Request) -> Response:
        return ok(self.p.dashboard(req.user_id, req.int("university_id", from_query=True)))

    def admin_funnel(self, req: Request) -> Response:
        return ok(self.p.funnel(req.user_id))

    def admin_support(self, req: Request) -> Response:
        return ok({"queue": self.p.support_queue(req.user_id),
                   "stats": self.p.support_stats(req.user_id)})

    def admin_reports(self, req: Request) -> Response:
        return ok(self.p.open_reports(req.user_id))

    def admin_impact(self, req: Request) -> Response:
        return ok(self.p.platform_impact(req.user_id))

    def admin_suspend(self, req: Request) -> Response:
        user = self.p.suspend_user(req.user_id, req.params["user_id"],
                                   req.str("reason", required=True))
        self.tokens.revoke_user(user.id)
        return ok(user)

    def admin_resolve(self, req: Request) -> Response:
        return ok(self.p.admin_resolve(req.user_id, req.params["rental_id"],
                                       req.bool("approved"), req.int("approved_amount", 0),
                                       req.str("note", "")))

    def admin_export(self, req: Request) -> Response:
        what = req.params["what"]
        if what == "rentals":
            return text(self.p.export_rentals_csv(req.user_id), "text/csv; charset=utf-8",
                        "rentals.csv")
        if what == "payments":
            return text(self.p.export_payments_csv(req.user_id), "text/csv; charset=utf-8",
                        "payments.csv")
        raise ex.NotFoundError("خروجی درخواستی وجود ندارد.")
