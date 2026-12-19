"""Dependency bundle injected into every service."""
from dataclasses import dataclass
from typing import Callable

from ..clock import Clock
from ..config import Settings
from ..integrations.interfaces import Notifier, PaymentGateway, UniversityVerifier
from ..repositories.base import UnitOfWork


@dataclass
class ServiceContext:
    uow_factory: Callable[[], UnitOfWork]
    verifier: UniversityVerifier
    gateway: PaymentGateway
    notifier: Notifier
    clock: Clock
    settings: Settings


class BaseService:
    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx

    def _uow(self) -> UnitOfWork:
        return self.ctx.uow_factory()
