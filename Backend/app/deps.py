from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from uuid import UUID
from sqlalchemy.orm import Session
from .db import get_db
from .models import Role, User
from .security import decode_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    try:
        payload = decode_token(token)
        user = db.get(User, UUID(payload.get("sub", "")))
    except (JWTError, ValueError, TypeError):
        user = None
    if not user or not user.is_active:
        raise HTTPException(401, "Invalid or expired credentials", headers={"WWW-Authenticate": "Bearer"})
    return user


def allow_roles(*roles: Role):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Your role cannot perform this action")
        if user.role in (Role.ADMIN, Role.TRUSTEE, Role.CENTRE) and not user.mfa_enabled:
            raise HTTPException(403, "MFA setup is required for this role")
        return user
    return dependency
