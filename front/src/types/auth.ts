/** Types for /api/auth/* — Authentication. */

export interface User {
  id: string;
  username: string;
  email: string;
  phone_number: string | null;
  first_name?: string;
  last_name?: string;
}

export interface RegisterInput {
  username: string;
  email: string;
  password: string;
}

export interface LoginInput {
  email: string;
  password: string;
  remember?: boolean;
}

export interface GoogleLoginInput {
  credential: string;
}

export interface PasswordResetRequestInput {
  email: string;
}

export interface PasswordResetConfirmInput {
  uid: string;
  token: string;
  password: string;
}

export interface SetPasswordInput {
  current_password?: string;
  new_password: string;
}

export interface UpdateProfileInput {
  phone_number?: string | null;
  first_name?: string;
  last_name?: string;
}
