from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Literal
from datetime import datetime

class LoginRequest(BaseModel):
    username: str
    password: str
    grant_type: Literal["password"] = "password"

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(default=900, description="Lifetime in seconds (max 900 / 15 minutes)")

class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = None
    grant_type: Literal["refresh_token"] = "refresh_token"

class LogoutRequest(BaseModel):
    refresh_token: Optional[str] = None

class JWTClaims(BaseModel):
    sub: str
    username: str
    role: str
    permissions: List[str]
    iat: int
    exp: int
    jti: Optional[str] = None

class UserResponse(BaseModel):
    id: str
    username: str
    role: str
    permissions: List[str] = []
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6)
    role: Literal["administrator", "operator", "viewer"] = "viewer"

class UserRoleUpdate(BaseModel):
    role: Literal["administrator", "operator", "viewer"]
