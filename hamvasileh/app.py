"""``Platform`` facade: the single entry point for a UI / REST API / CLI.

It only delegates; every rule lives in the services. Method names follow the
activity-diagram -> code mapping of the report (section 8-3).
"""
from datetime import date
from typing import Any, Dict, List, Optional, Sequence

from .domain.models import (Category, Item, Rental, SafePoint, University, User)
from .services.catalog import CatalogService, ItemListing
from .services.dispute import DisputeService
from .services.escrow import EscrowService
from .services.identity import IdentityService
from .services.profile import Profile, ProfileService
from .services.rental import RentalService
from .services.review import ReviewService
from .services.trust import TrustChange, TrustService, TrustSummary
from .services.context import ServiceContext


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

    # -- items (UC-04, UC-05) ---------------------------------------------
    def add_item(self, owner_id: int, title: str, daily_price: int, deposit_amount: int,
                 value: int, category_id: Optional[int] = None, description: str = "",
                 images: Sequence[str] = (), attributes: Optional[Dict[str, Any]] = None) -> Item:
        return self.catalog.add_item(owner_id, title, daily_price, deposit_amount, value,
                                     category_id, description, images, attributes)

    def set_item_listed(self, owner_id: int, item_id: int, listed: bool) -> Item:
        return self.catalog.set_item_listed(owner_id, item_id, listed)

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
        return self.rentals.request_rental(renter_id, item_id, start_date, end_date, message)

    def decide_request(self, owner_id: int, rental_id: int, approve: bool,
                       safe_point_id: Optional[int] = None, reason: str = "") -> Rental:
        return self.rentals.decide_request(owner_id, rental_id, approve, safe_point_id, reason)

    def pay(self, renter_id: int, rental_id: int) -> Rental:
        return self.rentals.pay(renter_id, rental_id)

    def handover(self, user_id: int, rental_id: int, safe_point_id: int,
                 photos: Sequence[str], notes: str = "") -> Rental:
        return self.rentals.handover(user_id, rental_id, safe_point_id, photos, notes)

    def return_item(self, renter_id: int, rental_id: int, safe_point_id: int,
                    photos: Sequence[str] = (), notes: str = "") -> Rental:
        return self.rentals.return_item(renter_id, rental_id, safe_point_id, photos, notes)

    def inspect_return(self, owner_id: int, rental_id: int, intact: bool,
                       care_score: Optional[int] = None, claimed_amount: Optional[int] = None,
                       evidence: Sequence[str] = (), notes: str = "") -> Rental:
        return self.rentals.inspect_return(owner_id, rental_id, intact, care_score,
                                           claimed_amount, evidence, notes)

    def admin_resolve(self, admin_id: int, rental_id: int, approved: bool,
                      approved_amount: int = 0, note: str = "") -> Rental:
        return self.disputes.admin_resolve(admin_id, rental_id, approved, approved_amount, note)

    def rate(self, user_id: int, rental_id: int, rating: int, comment: str = "") -> Rental:
        return self.reviews.rate(user_id, rental_id, rating, comment)

    def cancel_rental(self, user_id: int, rental_id: int, reason: str = "") -> Rental:
        return self.rentals.cancel_rental(user_id, rental_id, reason)

    def expire_overdue(self) -> List[int]:
        return self.rentals.expire_overdue()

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
