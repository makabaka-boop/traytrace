"""Auth dependencies: current user resolution and role guards."""
from typing import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import ROLE_ADMIN, ROLE_INSPECTOR, ROLE_KITCHEN
from app.database import get_db
from app.models import User
from app.security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="无效或过期的凭证",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exc
    uid = payload.get("uid")
    if uid is None:
        raise credentials_exc
    user = db.get(User, uid)
    if user is None or not user.is_active:
        raise credentials_exc
    return user


def require_roles(*roles: str) -> Callable[..., User]:
    def dependency(current: User = Depends(get_current_user)) -> User:
        if current.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="当前账号无权访问该资源",
            )
        return current

    return dependency


require_admin = require_roles(ROLE_ADMIN)
require_kitchen = require_roles(ROLE_KITCHEN)
require_inspector = require_roles(ROLE_INSPECTOR)
