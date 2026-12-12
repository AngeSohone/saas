from __future__ import annotations

from sqlmodel import Session

from gnango_messaging.tables import InboxMessage


def seen(session: Session, message_id: str, consumer: str) -> bool:
    return session.get(InboxMessage, (message_id, consumer)) is not None


def mark(session: Session, message_id: str, consumer: str, message_type: str) -> None:
    session.add(InboxMessage(message_id=message_id, consumer=consumer, message_type=message_type))
