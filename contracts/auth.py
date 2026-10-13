"""Model domain autentikasi dan otorisasi."""
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field

from .exceptions import ForbiddenError

class Role(str, Enum):
    """Peran pengguna pada sebuah tenant."""
    OWNER = "owner"
    GUEST = "guest"
    
    def satisfies(self, required: "Role") -> bool:
        """Memeriksa apakah peran memenuhi peran yang dibutuhkan."""
        if required == Role.GUEST:
            return True # owner and guest satisfy guest
        return self == required # if required is owner, only owner satisfies

class MembershipStatus(str, Enum):
    """Status keanggotaan pengguna pada sebuah tenant."""
    ACTIVE = "active"
    REVOKED = "revoked"
    PENDING = "pending"

class TenantScope(BaseModel):
    """Cakupan tenant beserta peran dan status keanggotaan."""
    tenant_id: str
    role: Role
    status: MembershipStatus

class Principal(BaseModel):
    """Identitas pengguna beserta cakupan tenant yang dimilikinya."""
    user_id: str
    scopes: List[TenantScope] = Field(default_factory=list)
    
    def get_tenant_scope(self, tenant_id: str) -> Optional[TenantScope]:
        """Mengambil cakupan tenant pengguna berdasarkan id tenant."""
        for scope in self.scopes:
            if scope.tenant_id == tenant_id:
                return scope
        return None

def authorize_tenant_access(principal: Principal, tenant_id: str, required_role: Role = Role.GUEST) -> TenantScope:
    """
    Authorizes a principal against a specific tenant scope.
    
    Security Rationale: Tenant scope resolution and access boundaries MUST be resolved 
    strictly from the verified server-side Membership concepts (the Principal object). 
    We intentionally do not rely on raw or unchecked client claims (like JWT payload) 
    to prevent cross-tenant spoofing attacks.

    Raises ForbiddenError if access is denied.
    Returns the resolved TenantScope if allowed.
    """
    scope = principal.get_tenant_scope(tenant_id)
    
    if not scope:
        raise ForbiddenError(f"Principal has no scope for tenant {tenant_id}")
        
    if scope.status != MembershipStatus.ACTIVE:
        raise ForbiddenError(f"Membership is not active for tenant {tenant_id}")
        
    if not scope.role.satisfies(required_role):
        raise ForbiddenError(f"Role {scope.role.value} does not satisfy required role {required_role.value}")
        
    return scope
