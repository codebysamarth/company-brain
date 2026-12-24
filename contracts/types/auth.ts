// Contract: Authentication & Role-Based Access Control

export type UserRole = "administrator" | "operator" | "viewer";

export type Permission =
  | "users:manage"
  | "roles:assign"
  | "workflows:trigger_all"
  | "workflows:trigger"
  | "workflows:view"
  | "workflows:cancel"
  | "governance:edit"
  | "governance:view"
  | "admin:access";

export interface LoginRequest {
  username: string;
  password: string;
  grant_type: "password";
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: "bearer";
  expires_in: number; // seconds, max 900 (15 min)
}

export interface RefreshRequest {
  refresh_token: string;
  grant_type: "refresh_token";
}

export interface LogoutRequest {
  refresh_token?: string;
}

export interface JWTClaims {
  sub: string; // user ID (UUID)
  username: string;
  role: UserRole;
  permissions: Permission[];
  exp: number; // expiration timestamp (seconds)
  iat: number; // issued at timestamp (seconds)
  jti?: string;
}

export interface UserResponse {
  id: string;
  username: string;
  role: UserRole;
  permissions: Permission[];
  created_at: string;
  updated_at: string;
}

export interface UserCreate {
  username: string;
  password: string;
  role: UserRole;
}

export interface UserRoleUpdate {
  role: UserRole;
}
