from typing import Optional
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.rbac import DEFAULT_ROLE_PERMISSIONS
from backend.app.core.security import hash_password
from backend.app.db.session import Base, SessionLocal, engine
from backend.app.models.auth import RolePermission, User, UserRole


def seed_role_permissions(db: Session) -> None:
    """Seed canonical role-to-permission mappings required by RBAC."""
    for role, permissions in DEFAULT_ROLE_PERMISSIONS.items():
        for perm in permissions:
            existing = (
                db.query(RolePermission)
                .filter(
                    RolePermission.role == role,
                    RolePermission.permission == perm,
                )
                .first()
            )
            if not existing:
                db.add(RolePermission(role=role, permission=perm))


def seed_demo_users(db: Session) -> None:
    """
    Seed development/test user accounts.
    Explicitly forbidden in production environments.
    """
    if settings.ENVIRONMENT == "production":
        raise RuntimeError("Demo user seeding is strictly prohibited in production environments.")

    demo_accounts = [
        ("admin", settings.DEV_ADMIN_PASSWORD or "AdminPass123!", UserRole.ADMINISTRATOR.value),
        ("operator", settings.DEV_OPERATOR_PASSWORD or "OperatorPass123!", UserRole.OPERATOR.value),
        ("viewer", settings.DEV_VIEWER_PASSWORD or "ViewerPass123!", UserRole.VIEWER.value),
    ]

    for username, password, role in demo_accounts:
        user = db.query(User).filter(User.username == username).first()
        if not user:
            db.add(
                User(
                    username=username,
                    password_hash=hash_password(password),
                    role=role,
                )
            )


def init_db(db: Optional[Session] = None, include_demo_users: Optional[bool] = None) -> None:
    """
    Initialize database tables, role permissions, and (in non-production only)
    optional development seed accounts.
    """
    Base.metadata.create_all(bind=engine)

    close_db = False
    if db is None:
        db = SessionLocal()
        close_db = True

    try:
        seed_role_permissions(db)

        should_seed_demo = (
            bool(include_demo_users)
            if include_demo_users is not None
            else bool(settings.SEED_DEMO_USERS)
        )
        if should_seed_demo:
            if settings.ENVIRONMENT == "production":
                raise RuntimeError("Cannot enable demo user seeding in production.")
            seed_demo_users(db)

        db.commit()
    finally:
        if close_db:
            db.close()


if __name__ == "__main__":
    print("Initializing database...")
    init_db()
    print("Database initialized successfully.")
