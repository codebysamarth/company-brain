from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.security import hash_password
from backend.app.core.rbac import require_permissions, get_permissions_for_role
from backend.app.db.session import get_db
from backend.app.models.auth import User
from backend.app.schemas.auth import UserResponse, UserCreate, UserRoleUpdate

router = APIRouter(prefix="/admin", tags=["Admin User Management"])

@router.get(
    "/users",
    response_model=List[UserResponse],
    dependencies=[Depends(require_permissions("users:manage"))]
)
def list_users(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    """
    List all users with their roles and permission sets (Administrator only).
    """
    users = db.query(User).offset(skip).limit(limit).all()
    results = []
    for user in users:
        permissions = get_permissions_for_role(user.role, db)
        results.append(
            UserResponse(
                id=user.id,
                username=user.username,
                role=user.role,
                permissions=permissions,
                created_at=user.created_at,
                updated_at=user.updated_at
            )
        )
    return results

@router.post(
    "/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permissions("users:manage"))]
)
def create_user(
    user_in: UserCreate,
    db: Session = Depends(get_db)
):
    """
    Create a new user account with specified role (Administrator only).
    """
    existing_user = db.query(User).filter(User.username == user_in.username).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already registered"
        )
    
    new_user = User(
        username=user_in.username,
        password_hash=hash_password(user_in.password),
        role=user_in.role
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    
    permissions = get_permissions_for_role(new_user.role, db)
    return UserResponse(
        id=new_user.id,
        username=new_user.username,
        role=new_user.role,
        permissions=permissions,
        created_at=new_user.created_at,
        updated_at=new_user.updated_at
    )

@router.put(
    "/users/{user_id}/role",
    response_model=UserResponse,
    dependencies=[Depends(require_permissions("roles:assign"))]
)
def update_user_role(
    user_id: str,
    role_update: UserRoleUpdate,
    db: Session = Depends(get_db)
):
    """
    Assign or update the role for an existing user (Administrator only).
    """
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    user.role = role_update.role
    db.commit()
    db.refresh(user)
    
    permissions = get_permissions_for_role(user.role, db)
    return UserResponse(
        id=user.id,
        username=user.username,
        role=user.role,
        permissions=permissions,
        created_at=user.created_at,
        updated_at=user.updated_at
    )
