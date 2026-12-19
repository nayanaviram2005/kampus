"""Declarative workflows. Each request kind (complaint, gate pass, certificate) is a table of
allowed moves, who may make them, and how long each state may wait. The engine enforces the
table; nothing else is allowed to change a request's status."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Request
from app.security.principal import Principal

# Pseudo-roles a transition may name, besides real staff roles:
REQUESTER = "requester"  # the student who raised it
ASSIGNEE = "assignee"  # the staff member it is currently assigned to
SYSTEM = "system"  # timers and workers, never a person
GUARDIAN = "guardian"  # a parent acting through a one-time link, not a logged-in user

Guard = Callable[[Session, Principal, Request], bool]
# Called inside the same transaction right after a change, so anything it queues (notifications)
# commits or rolls back together with the change itself.
AfterMove = Callable[[Session, Request, str, Principal], None]  # (session, request, action, actor)
AfterEscalate = Callable[[Session, Request], None]


@dataclass(frozen=True)
class Transition:
    action: str
    sources: frozenset[str]
    target: str
    allowed: frozenset[str]  # role names and pseudo-roles; ANY of them is enough
    guard: Guard | None = None  # extra object-level check (e.g. warden of THAT hostel)
    needs_note: bool = False  # e.g. a rejection must say why


def move(
    action: str, sources: str | set[str], target: str, allowed: set[str],
    guard: Guard | None = None, needs_note: bool = False,
) -> Transition:  # fmt: skip
    src = {sources} if isinstance(sources, str) else sources
    return Transition(action, frozenset(src), target, frozenset(allowed), guard, needs_note)


@dataclass(frozen=True)
class Workflow:
    kind: str
    prefix: str  # reference prefix, e.g. "CMP"
    initial: str
    terminal: frozenset[str]
    transitions: tuple[Transition, ...]
    # hours a request may sit in a state before it is overdue; absent state = no deadline
    sla_hours: dict[str, float] = field(default_factory=dict)
    # hours added after each escalation (the next tier gets this long)
    escalation_hours: float = 24.0
    max_escalation: int = 3
    # states where the deadline depends on the request itself (e.g. promised return time)
    deadline_for: dict[str, Callable[[Request], datetime | None]] = field(default_factory=dict)
    # extra states a request may be created in; the first is `initial`
    extra_starts: frozenset[str] = frozenset()
    # deadlines skip Sundays and listed holidays (office work), instead of running by the clock
    office_days: bool = False
    on_move: AfterMove | None = None
    on_escalate: AfterEscalate | None = None

    @property
    def starts(self) -> frozenset[str]:
        return frozenset({self.initial}) | self.extra_starts

    def find(self, action: str, status: str) -> Transition | None:
        for t in self.transitions:
            if t.action == action and status in t.sources:
                return t
        return None

    def actions_from(self, status: str) -> list[Transition]:
        return [t for t in self.transitions if status in t.sources]

    def states(self) -> set[str]:
        out = {self.initial} | set(self.terminal)
        for t in self.transitions:
            out |= t.sources | {t.target}
        return out


_REGISTRY: dict[str, Workflow] = {}


def register(workflow: Workflow) -> Workflow:
    """Register after checking the table makes sense, so mistakes fail at import, not in prod."""
    states = workflow.states()
    if not workflow.extra_starts <= states:
        raise ValueError(f"{workflow.kind}: unknown start states")
    for t in workflow.transitions:
        if t.sources & workflow.terminal:
            raise ValueError(f"{workflow.kind}: '{t.action}' leaves a terminal state")
        if not t.allowed:
            raise ValueError(f"{workflow.kind}: '{t.action}' has nobody allowed to do it")
    for state in workflow.sla_hours:
        if state not in states or state in workflow.terminal:
            raise ValueError(f"{workflow.kind}: SLA on unknown or terminal state '{state}'")
    stuck = states - workflow.terminal - {s for t in workflow.transitions for s in t.sources}
    if stuck:
        raise ValueError(f"{workflow.kind}: states with no way out: {sorted(stuck)}")
    _REGISTRY[workflow.kind] = workflow
    return workflow


def get(kind: str) -> Workflow:
    try:
        return _REGISTRY[kind]
    except KeyError:
        raise KeyError(f"no workflow registered for '{kind}'") from None
