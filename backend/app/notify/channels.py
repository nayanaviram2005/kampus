"""Delivery channels. A channel either delivers or raises; the worker handles the retrying."""

from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.orm import Session

from app.models import AppFlag, Notification, SmsMessage


class DeliveryError(Exception):
    """Temporary failure: try again later."""


class Channel(Protocol):
    def deliver(self, session: Session, n: Notification, *, text: str, mobile: str) -> None: ...


class InAppChannel:
    """The notification row IS the in-app message; the inbox reads it. Nothing to send."""

    def deliver(self, session: Session, n: Notification, *, text: str, mobile: str) -> None:
        return None


class SimulatedSmsGateway:
    """Stands in for a real SMS provider: records the message where the phone simulator shows
    it. `up = False` makes it fail, to demonstrate retry and fallback to in-app."""

    def __init__(self) -> None:
        self.up = True

    def deliver(self, session: Session, n: Notification, *, text: str, mobile: str) -> None:
        flag = session.get(AppFlag, "sms_down")
        if not self.up or (flag is not None and flag.value):
            raise DeliveryError("SMS gateway unreachable")
        session.add(
            SmsMessage(to_mobile=mobile, body=text, at=datetime.now(UTC), notification_id=n.id)
        )


sms_gateway = SimulatedSmsGateway()
CHANNELS: dict[str, Channel] = {"in_app": InAppChannel(), "sms": sms_gateway}
