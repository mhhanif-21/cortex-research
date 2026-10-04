import pytest
from contracts.auth import (
    Role,
    MembershipStatus,
    TenantScope,
    Principal,
    authorize_tenant_access
)
from contracts.exceptions import ForbiddenError

def test_owner_active_membership_accepted():
    principal = Principal(
        user_id="user1",
        scopes=[
            TenantScope(tenant_id="tenant1", role=Role.OWNER, status=MembershipStatus.ACTIVE)
        ]
    )
    scope = authorize_tenant_access(principal, "tenant1", required_role=Role.OWNER)
    assert scope.role == Role.OWNER

def test_guest_active_membership_accepted():
    principal = Principal(
        user_id="user1",
        scopes=[
            TenantScope(tenant_id="tenant1", role=Role.GUEST, status=MembershipStatus.ACTIVE)
        ]
    )
    scope = authorize_tenant_access(principal, "tenant1", required_role=Role.GUEST)
    assert scope.role == Role.GUEST
    
    # Guest trying to access owner resource
    with pytest.raises(ForbiddenError):
        authorize_tenant_access(principal, "tenant1", required_role=Role.OWNER)

def test_revoked_membership_rejected():
    principal = Principal(
        user_id="user1",
        scopes=[
            TenantScope(tenant_id="tenant1", role=Role.OWNER, status=MembershipStatus.REVOKED)
        ]
    )
    with pytest.raises(ForbiddenError) as exc:
        authorize_tenant_access(principal, "tenant1")
    assert "not active" in str(exc.value)

def test_no_membership_rejected():
    principal = Principal(
        user_id="user1",
        scopes=[
            TenantScope(tenant_id="tenant2", role=Role.OWNER, status=MembershipStatus.ACTIVE)
        ]
    )
    # Trying to access tenant1 while only having scope for tenant2
    with pytest.raises(ForbiddenError) as exc:
        authorize_tenant_access(principal, "tenant1")
    assert "no scope" in str(exc.value)

def test_role_satisfies():
    assert Role.OWNER.satisfies(Role.GUEST)
    assert Role.OWNER.satisfies(Role.OWNER)
    assert Role.GUEST.satisfies(Role.GUEST)
    assert not Role.GUEST.satisfies(Role.OWNER)
