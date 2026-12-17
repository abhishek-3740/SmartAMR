import { apiClient } from './client';
import type { AuthResponse, Credentials } from '../types';

export const authApi = {
  // Backend uses OAuth2PasswordRequestForm → must be x-www-form-urlencoded.
  login: async (credentials: Credentials): Promise<AuthResponse> => {
    const form = new URLSearchParams();
    form.append('username', credentials.username);
    form.append('password', credentials.password);

    return apiClient.post<AuthResponse>('/auth/login', form, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    });
  },

  // POST /auth/signup → { message }. Does NOT return a token.
  signup: async (credentials: Credentials): Promise<{ message: string }> => {
    return apiClient.post<{ message: string }>('/auth/signup', credentials);
  },
};
