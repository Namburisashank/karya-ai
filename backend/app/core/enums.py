
from enum import StrEnum


class Language(StrEnum):
    ENGLISH = "en-IN"
    TELUGU = "te-IN"
    HINDI = "hi-IN"


class InputType(StrEnum):
    TEXT = "text"
    VOICE = "voice"


class WorkflowStatus(StrEnum):
    PENDING = "pending"
    PLANNING = "planning"
    NEEDS_INPUT = "needs_input"
    READY = "ready"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ActionStatus(StrEnum):
    PENDING = "pending"
    BLOCKED = "blocked"
    READY = "ready"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class ActionType(StrEnum):
    GENERATE_DOCUMENT = "generate_document"
    PREPARE_EMAIL = "prepare_email"
    CREATE_GMAIL_DRAFT = "create_gmail_draft"
    SEND_EMAIL = "send_email"
    CHECK_CALENDAR_AVAILABILITY = "check_calendar_availability"
    CREATE_CALENDAR_EVENT = "create_calendar_event"
    GENERATE_CALENDAR_FILE = "generate_calendar_file"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ArtifactType(StrEnum):
    DOCUMENT = "document"
    EMAIL_DRAFT = "email_draft"
    CALENDAR_FILE = "calendar_file"
    AUDIO = "audio"


class ConnectionProvider(StrEnum):
    GOOGLE = "google"


class ConnectionStatus(StrEnum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    EXPIRED = "expired"
    REVOKED = "revoked"


class LogLevel(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
