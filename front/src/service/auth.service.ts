import { apiFetch } from "../lib/api";
import type {
  GoogleLoginInput,
  LoginInput,
  PasswordResetConfirmInput,
  PasswordResetRequestInput,
  RegisterInput,
  SetPasswordInput,
  UpdateProfileInput,
  User,
} from "../types/auth";

export function register(input: RegisterInput, signal?: AbortSignal): Promise<User> {
  return apiFetch<User>("/api/auth/register/", {
    method: "POST",
    body: JSON.stringify(input),
    signal,
  });
}

export function login(input: LoginInput, signal?: AbortSignal): Promise<User> {
  return apiFetch<User>("/api/auth/login/", {
    method: "POST",
    body: JSON.stringify(input),
    signal,
  });
}

export function googleLogin(input: GoogleLoginInput, signal?: AbortSignal): Promise<User> {
  return apiFetch<User>("/api/auth/google/", {
    method: "POST",
    body: JSON.stringify(input),
    signal,
  });
}

export function logout(signal?: AbortSignal): Promise<{ message: string }> {
  return apiFetch<{ message: string }>("/api/auth/logout/", {
    method: "POST",
    signal,
  });
}

export function refreshSession(signal?: AbortSignal): Promise<User> {
  return apiFetch<User>("/api/auth/refresh/", {
    method: "POST",
    signal,
  });
}

export function getCurrentUser(signal?: AbortSignal): Promise<User> {
  return apiFetch<User>("/api/auth/me/", { method: "GET", signal });
}

export function updateProfile(input: UpdateProfileInput, signal?: AbortSignal): Promise<User> {
  return apiFetch<User>("/api/auth/me/", {
    method: "PATCH",
    body: JSON.stringify(input),
    signal,
  });
}

export function requestPasswordReset(
  input: PasswordResetRequestInput,
  signal?: AbortSignal,
): Promise<{ message: string }> {
  return apiFetch<{ message: string }>("/api/auth/password-reset/", {
    method: "POST",
    body: JSON.stringify(input),
    signal,
  });
}

export function confirmPasswordReset(
  input: PasswordResetConfirmInput,
  signal?: AbortSignal,
): Promise<{ message: string }> {
  return apiFetch<{ message: string }>("/api/auth/password-reset/confirm/", {
    method: "POST",
    body: JSON.stringify(input),
    signal,
  });
}

export function setPassword(
  input: SetPasswordInput,
  signal?: AbortSignal,
): Promise<{ message: string }> {
  return apiFetch<{ message: string }>("/api/auth/set-password/", {
    method: "POST",
    body: JSON.stringify(input),
    signal,
  });
}
