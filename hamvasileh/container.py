"""Composition root: the ONLY place that chooses concrete implementations."""
from typing import Callable, Optional

from .app import Platform
from .clock import Clock, SystemClock
from .config import Settings
from .integrations.interfaces import Notifier, PaymentGateway, UniversityVerifier
from .integrations.mocks import MockNotifier, MockPaymentGateway, MockUniversityVerifier
from .repositories.base import UnitOfWork
from .repositories.memory import InMemoryDatabase, InMemoryUnitOfWork
from .services.context import ServiceContext


def build_platform(*, settings: Optional[Settings] = None, clock: Optional[Clock] = None,
                   verifier: Optional[UniversityVerifier] = None,
                   gateway: Optional[PaymentGateway] = None,
                   notifier: Optional[Notifier] = None,
                   uow_factory: Optional[Callable[[], UnitOfWork]] = None) -> Platform:
    """Wire a Platform. Everything defaults to in-memory/mock implementations;
    pass real adapters (SQL unit of work, bank gateway, SMS notifier, university
    SSO) to go to production without touching business code."""
    if uow_factory is None:
        db = InMemoryDatabase()
        uow_factory = lambda: InMemoryUnitOfWork(db)  # noqa: E731
    ctx = ServiceContext(
        uow_factory=uow_factory,
        verifier=verifier or MockUniversityVerifier(),
        gateway=gateway or MockPaymentGateway(),
        notifier=notifier or MockNotifier(),
        clock=clock or SystemClock(),
        settings=settings or Settings(),
    )
    return Platform(ctx)
