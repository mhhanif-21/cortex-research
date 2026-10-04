"""
Domain exceptions for cortex_research.
"""
from typing import Optional, Dict, Any
from .errors import ErrorCode

class DomainError(Exception):
    def __init__(self, message: str, code: ErrorCode, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}

class UnauthorizedError(DomainError):
    def __init__(self, message: str = "Authentication required", details: Optional[Dict[str, Any]] = None):
        super().__init__(message, ErrorCode.UNAUTHORIZED, details)

class ForbiddenError(DomainError):
    def __init__(self, message: str = "Access denied", details: Optional[Dict[str, Any]] = None):
        super().__init__(message, ErrorCode.FORBIDDEN, details)
