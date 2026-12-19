from __future__ import annotations

from dataclasses import dataclass

from gnango_kernel.clock import Clock

from account.application.integrations import Operator
from account.domain import portfolio_link as link


@dataclass(frozen=True)
class CreatePortfolioLink:
    """A platform admin creates a link to the private portfolio, valid for 24 hours."""

    secret: bytes
    clock: Clock

    def __call__(self, operator: Operator) -> link.IssuedLink:
        operator.require_admin()
        return link.issue(self.secret, self.clock.now())


@dataclass(frozen=True)
class CheckPortfolioLink:
    secret: bytes
    clock: Clock

    def __call__(self, token: str) -> link.LinkState:
        return link.check(self.secret, token, self.clock.now())
