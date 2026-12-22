"""Composition root: the ONLY place that chooses concrete implementations."""
from typing import Callable, Optional

from .app import Platform
from .clock import Clock, SystemClock
from .config import Settings
from .integrations.interfaces import (CodeGenerator, Notifier, PaymentGateway,
                                      SecureCodeGenerator, UniversityVerifier)
from .integrations.notifiers import InboxNotifier
from .integrations.mocks import MockNotifier, MockPaymentGateway, MockUniversityVerifier
from .repositories.base import UnitOfWork
from .repositories.memory import InMemoryDatabase, InMemoryUnitOfWork
from .services.context import ServiceContext
from .services.preferences import PreferenceAwareNotifier


def build_platform(*, settings: Optional[Settings] = None, clock: Optional[Clock] = None,
                   verifier: Optional[UniversityVerifier] = None,
                   gateway: Optional[PaymentGateway] = None,
                   notifier: Optional[Notifier] = None,
                   uow_factory: Optional[Callable[[], UnitOfWork]] = None,
                   codes: Optional[CodeGenerator] = None,
                   inbox: bool = True,
                   preferences: bool = True,
                   db_path: Optional[str] = None) -> Platform:
    """Wire a Platform. Everything defaults to in-memory/mock implementations;
    pass real adapters (SQL unit of work, bank gateway, SMS notifier, university
    SSO) to go to production without touching business code.

    ``db_path`` is a shortcut for the bundled SQLite backend (``":memory:"`` or
    a file path); it is ignored when an explicit ``uow_factory`` is given."""
    if uow_factory is None and db_path is not None:
        from .repositories.sqlite import sqlite_uow_factory
        uow_factory = sqlite_uow_factory(db_path)
    if uow_factory is None:
        db = InMemoryDatabase()
        uow_factory = lambda: InMemoryUnitOfWork(db)  # noqa: E731
    clock = clock or SystemClock()
    channel: Notifier = notifier or MockNotifier()
    if preferences:  # users may mute non-critical kinds on the external channel
        channel = PreferenceAwareNotifier(channel, uow_factory)
    if inbox:  # every notification is also kept in the in-app inbox
        channel = InboxNotifier(channel, uow_factory, clock)
    ctx = ServiceContext(
        uow_factory=uow_factory,
        verifier=verifier or MockUniversityVerifier(),
        gateway=gateway or MockPaymentGateway(),
        notifier=channel,
        clock=clock,
        settings=settings or Settings(),
        codes=codes or SecureCodeGenerator(),
    )
    return Platform(ctx)
