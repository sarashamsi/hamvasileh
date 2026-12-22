"""Domain errors. Messages are user-facing (Persian); the API layer can map
each class to an HTTP status (404, 422, 409, 403, ...)."""


class PlatformError(Exception):
    """Base class for every business-rule violation."""


class NotFoundError(PlatformError):
    """Entity does not exist."""


class ValidationError(PlatformError):
    """Input is malformed or violates a business constraint."""


class DuplicateError(PlatformError):
    """Unique constraint violated (mobile, student number, ...)."""


class PermissionDeniedError(PlatformError):
    """Actor is not allowed to perform this operation on this entity."""


class NotVerifiedError(PlatformError):
    """User identity is not verified by the university."""


class InvalidStateError(PlatformError):
    """Operation is not allowed in the current rental state."""


class TrustLevelError(PlatformError):
    """Item value exceeds the renter's trust-level cap."""


class SafePointError(PlatformError):
    """Missing / mismatching safe handover point."""


class DateConflictError(PlatformError):
    """Requested period overlaps another committed rental of the item."""


class PaymentFailedError(PlatformError):
    """Payment gateway rejected the charge."""


class SuspendedError(PermissionDeniedError):
    """Account has been suspended by moderation."""


class BlockedError(PermissionDeniedError):
    """One of the parties has blocked the other."""


class CouponError(ValidationError):
    """Coupon is unknown, expired, exhausted or not applicable."""


class HandoverCodeError(ValidationError):
    """Wrong / used / locked handover confirmation code."""


class AppealError(InvalidStateError):
    """Appeal not allowed (deadline passed, already filed, nothing to appeal)."""


class RateLimitError(PlatformError):
    """Too many operations in a short window."""
