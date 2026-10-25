"""Pengecualian domain untuk cortex_research."""
from typing import Optional, Dict, Any
from .errors import ErrorCode

class DomainError(Exception):
    """Kesalahan domain dasar beserta kode dan detail tambahannya."""
    def __init__(self, message: str, code: ErrorCode, details: Optional[Dict[str, Any]] = None):
        """Menetapkan pesan dan metadata kegagalan DomainError dari parameter konstruktor."""
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}

class UnauthorizedError(DomainError):
    """Kesalahan autentikasi yang diperlukan pada operasi domain."""
    def __init__(self, message: str = "Authentication required", details: Optional[Dict[str, Any]] = None):
        """Menetapkan pesan dan metadata kegagalan UnauthorizedError dari parameter konstruktor."""
        super().__init__(message, ErrorCode.UNAUTHORIZED, details)

class ForbiddenError(DomainError):
    """Kesalahan akses ditolak pada operasi domain."""
    def __init__(self, message: str = "Access denied", details: Optional[Dict[str, Any]] = None):
        """Menetapkan pesan dan metadata kegagalan ForbiddenError dari parameter konstruktor."""
        super().__init__(message, ErrorCode.FORBIDDEN, details)
