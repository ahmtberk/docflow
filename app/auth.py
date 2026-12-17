from secrets import token_urlsafe
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field, SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import hash_password, issue_token, read_token, verify_password

router = APIRouter(tags=["Account"])
DB = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)
dummy_hash = hash_password(token_urlsafe(32))


class LoginRequest(BaseModel):
    email: EmailStr = Field(max_length=255)
    password: SecretStr = Field(min_length=1, max_length=256)


class RegisterRequest(LoginRequest):
    password: SecretStr = Field(min_length=8, max_length=256)


class UserResponse(BaseModel):
    id: int
    email: str


class LoginResponse(UserResponse):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 1800


def current_user(
    request: Request,
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    denied = HTTPException(
        401, "Login required", headers={"WWW-Authenticate": "Bearer"}
    )
    if not credentials:
        raise denied
    try:
        user_id = read_token(credentials.credentials, request.app.state.secret)
    except jwt.InvalidTokenError:
        raise denied from None
    user = db.get(User, user_id)
    if user is None:
        raise denied
    return user


Account = Annotated[User, Depends(current_user)]


@router.post("/register", status_code=201, response_model=UserResponse)
def register(data: RegisterRequest, db: DB):
    email = data.email.lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(409, "Email already registered")
    user = User(
        email=email, password_hash=hash_password(data.password.get_secret_value())
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email already registered") from None
    return user


@router.post("/login", response_model=LoginResponse)
def login(data: LoginRequest, request: Request, db: DB):
    # Prefer an exact match for older installations with mixed-case addresses.
    matches = db.scalars(
        select(User).where(func.lower(User.email) == data.email.lower())
    ).all()
    user = next((u for u in matches if u.email == data.email), None)
    if len(matches) == 1:
        user = matches[0]
    encoded = user.password_hash if user else dummy_hash
    if not verify_password(data.password.get_secret_value(), encoded) or not user:
        raise HTTPException(401, "Invalid email or password")
    return LoginResponse(
        id=user.id,
        email=user.email,
        access_token=issue_token(user.id, request.app.state.secret),
    )


@router.get("/me", response_model=UserResponse)
def me(user: Account):
    return user
