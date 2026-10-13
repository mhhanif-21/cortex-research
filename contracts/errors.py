
"""
Standard Error Code Constants.
"""
from enum import Enum

class ErrorCode(str, Enum):
    """
    Standard error codes for cortex_research API.
    Maps conceptually to HTTP status codes for the envelope.
    """
    UNAUTHORIZED = "unauthorized"                     # 401
    FORBIDDEN = "forbidden"                           # 403
    NOT_FOUND = "not_found"                           # 404
    CONFLICT = "conflict"                             # 409
    GONE = "gone"                                     # 410
    BAD_REQUEST = "bad_request"                       # 400
    VALIDATION_ERROR = "validation_error"             # 422
    RATE_LIMITED = "rate_limited"                     # 429
    QUOTA_EXHAUSTED = "quota_exhausted"               # 429
    PAYLOAD_TOO_LARGE = "payload_too_large"           # 413
    UNAVAILABLE = "unavailable"                       # 503
    MODEL_STORAGE_UNAVAILABLE = "model_storage_unavailable"  # 503
    WITHDRAWN_CONFIRMATION_REQUIRED = "withdrawn_confirmation_required"  # 409
    INTERNAL_ERROR = "internal_error"                 # 500, 502, 503
    HTTP_ERROR = "http_error"                         # Framework HTTPException
