"""Dependency bundle injected into every service."""
from dataclasses import dataclass, field
from typing import Callable

from ..clock import Clock
from ..config import Settings
from ..integrations.interfaces import (CodeGenerator, Notifier, PaymentGateway,
                                      SecureCodeGenerator, UniversityVerifier)
from ..repositories.base import UnitOfWork


@dataclass
class ServiceContext:
    uow_factory: Callable[[], UnitOfWork]
    verifier: UniversityVerifier
    gateway: PaymentGateway
    notifier: Notifier
    clock: Clock
    settings: Settings
    codes: CodeGenerator = field(default_factory=SecureCodeGenerator)


class BaseService:
    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx

    def _uow(self) -> UnitOfWork:
        return self.ctx.uow_factory()

    def _now(self):
        return self.ctx.clock.now()

    def _today(self):
        return self.ctx.clock.today()

    def _notify(self, user_id: int, kind, message: str) -> None:
        self.ctx.notifier.send(user_id, kind, message)

    def _notify_many(self, user_ids, kind, message: str) -> None:
        for uid in dict.fromkeys(user_ids):   # de-duplicate, keep order
            self.ctx.notifier.send(uid, kind, message)

