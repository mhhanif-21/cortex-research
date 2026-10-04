
"""
Standard Error Code Constants.
"""
from enum import Enum

class ErrorCode(str, Enum):
    """
    Standard error codes for cortex_research API.
    Maps conceptually to HTTP status codes for the envelope.
    """
    UNAUTHORIZED = "unauthorized"           # 401
    FORBIDDEN = "forbidden"                 # 403
    NOT_FOUND = "not_found"                 # 404
    CONFLICT = "conflict"                   # 409
    GONE = "gone"                           # 410
    VALIDATION_ERROR = "validation_error"   # 422
    RATE_LIMITED = "rate_limited"           # 429
    PAYLOAD_TOO_LARGE = "payload_too_large" # 413
    INTERNAL_ERROR = "internal_error"       # 500, 502, 503
