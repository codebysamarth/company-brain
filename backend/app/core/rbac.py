from typing import List, Callable, Set
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from backend.app.core.security import decode_access_token
from backend.app.db.session import get_db
from backend.app.models.auth import User, RolePermission, UserRole

security_scheme = HTTPBearer(auto_error=False)

DEFAULT_ROLE_PERMISSIONS = {
    UserRole.ADMINISTRATOR.value: [
        "users:manage",
        "roles:assign",
        "workflows:trigger_all",
        "workflows:trigger",
        "workflows:view",
        "workflows:cancel",
        "governance:edit",
        "governance:view",
        "admin:access"
    ],
    UserRole.OPERATOR.value: [
        "workflows:trigger",
        "workflows:view",
        "workflows:cancel",
        "governance:edit",
        "governance:view"
    ],
    UserRole.VIEWER.value: [
        "workflows:view",
        "governance:view"
    ]
}

def get_permissions_for_role(role: str, db: Session) -> List[str]:
    """Retrieve permissions for a given role from database, falling back to defaults."""
    perms = db.query(RolePermission.permission).filter(RolePermission.role == role).all()
    if perms:
        return [p[0] for p in perms]
    return DEFAULT_ROLE_PERMISSIONS.get(role, [])

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security_scheme),
    db: Session = Depends(get_db)
) -> User:
    """Validate Bearer token and return the current authenticated User object."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided",
            headers={"WWW-Authenticate": "Bearer"}
        )
    
    payload = decode_access_token(credentials.credentials)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"}
        )
    
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
            headers={"WWW-Authenticate": "Bearer"}
        )
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"}
        )
    
    return user

def require_permissions(*required_permissions: str) -> Callable:
    """Dependency factory that checks if current user has all required permissions."""
    def permission_checker(
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db)
    ) -> User:
        user_permissions = set(get_permissions_for_role(current_user.role, db))
        missing = set(required_permissions) - user_permissions
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: Missing required permission(s): {', '.join(missing)}"
            )
        return current_user

    return permission_checker

def require_role(*allowed_roles: str) -> Callable:
    """Dependency factory that checks if current user belongs to one of allowed roles."""
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: Role '{current_user.role}' is not authorized"
            )
        return current_user

    return role_checker


ADMIN_ONLY_WORKFLOW_TYPES = {"prompt_regression_test"}


def enforce_workflow_trigger_permissions(workflow_type: str, current_user: User, db: Session) -> None:
    """Ensure elevated/regression workflow types require workflows:trigger_all."""
    if workflow_type in ADMIN_ONLY_WORKFLOW_TYPES:
        user_perms = set(get_permissions_for_role(current_user.role, db))
        if "workflows:trigger_all" not in user_perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Forbidden: Workflow type '{workflow_type}' requires "
                    "'workflows:trigger_all' permission"
                ),
            )
