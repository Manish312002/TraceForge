
class TraceForgeError(Exception):
    """Base exception for all TraceForge errors."""


class DomainValidationError(TraceForgeError, ValueError):
    """Base exception for domain validation errors."""


class InvalidIdentifierError(DomainValidationError):
    """Invalid trace or span identifier."""


class TraceSpanMismatchError(DomainValidationError):
    """Span belongs to a different trace."""


class DuplicateSpanError(DomainValidationError):
    """Duplicate span identifier."""


class SelfParentError(DomainValidationError):
    """A span cannot be its own parent."""


class UnknownParentError(DomainValidationError):
    """Referenced parent span does not exist."""


class MultipleRootSpansError(DomainValidationError):
    """Trace contains multiple root spans."""


class MissingRootSpanError(DomainValidationError):
    """Trace does not contain a root span."""


class CircularParentError(DomainValidationError):
    """Raised when a circular parent relationship is detected."""