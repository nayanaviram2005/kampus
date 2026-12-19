"""Who is making the request, as the rest of the code sees them."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RoleScope:
    """One staff role and what it applies to (None = not scoped on that dimension)."""

    role: str
    hostel_id: int | None = None
    department_id: int | None = None
    gate_id: int | None = None
    mess_id: int | None = None


@dataclass(frozen=True)
class Principal:
    kind: str  # "student" or "staff"
    id: int
    key: str  # registration number or staff code
    must_change_password: bool = False
    must_enroll_2fa: bool = False
    scopes: tuple[RoleScope, ...] = field(default_factory=tuple)

    @property
    def roles(self) -> frozenset[str]:
        return frozenset({"student"} if self.kind == "student" else {s.role for s in self.scopes})

    def has_role(self, *names: str) -> bool:
        return bool(self.roles & set(names))
