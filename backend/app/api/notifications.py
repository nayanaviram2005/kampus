from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.notify import service, templates
from app.security.principal import Principal

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def _view(n) -> dict:
    return {
        "id": n.id,
        "text": templates.render(n.template, n.language, n.params),
        "at": n.created_at,
        "read": n.read_at is not None,
        "acted": n.acted_at is not None,
        "request_id": n.request_id,
    }


@router.get("")
def my_inbox(
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    items = service.inbox(session, who)
    return {"unread": service.unread_count(session, who), "items": [_view(n) for n in items]}


@router.post("/{notification_id}/read")
def read(
    notification_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    if not service.mark_read(session, who, notification_id):
        raise HTTPException(404, "not found")
    return {"status": "read"}


@router.post("/{notification_id}/acted")
def acted(
    notification_id: int,
    who: Principal = Depends(settled_principal),
    session: Session = Depends(get_session, scope="function"),
) -> dict:
    if not service.mark_acted(session, who, notification_id):
        raise HTTPException(404, "not found")
    return {"status": "acted"}
