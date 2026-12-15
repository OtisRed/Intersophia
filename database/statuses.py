"""Stable SQLite and API values for lifecycle states."""
from enum import StrEnum


class InvitationStatus(StrEnum):
    ACTIVE = "active"
    USED = "used"
    EXPIRED = "expired"
    REVOKED = "revoked"


class TopicStatus(StrEnum):
    ACTIVE = "active"
    HIDDEN = "hidden"
    DELETED = "deleted"
    PUBLISHED = "published"


class AnnotationPublicationState(StrEnum):
    SENDING = "sending"
    CHECKING = "checking"
    FAILED = "failed"
    PUBLISHED = "published"


PENDING_ANNOTATION_PUBLICATION_STATES = (
    AnnotationPublicationState.SENDING,
    AnnotationPublicationState.CHECKING,
)
