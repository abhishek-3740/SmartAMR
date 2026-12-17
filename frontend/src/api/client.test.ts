import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient, isAuthEndpoint, navigation } from './client';
import { useAuthStore } from '../store/authStore';
import { getAuthToken } from '../utils/auth';

const originalAdapter = apiClient.instance.defaults.adapter;

const rejectWith401 = (url: string) => {
  apiClient.instance.defaults.adapter = async (config) => {
    const error = Object.assign(new Error('Unauthorized'), {
      isAxiosError: true,
      config: { ...config, url },
      response: { status: 401, data: { detail: 'Unauthorized' } },
    });
    throw error;
  };
};

beforeEach(() => {
  localStorage.clear();
  useAuthStore.setState({ user: null, token: null, isLoading: false, error: null });
});

afterEach(() => {
  apiClient.instance.defaults.adapter = originalAdapter;
  vi.restoreAllMocks();
});

describe('isAuthEndpoint', () => {
  it('identifies login and signup routes', () => {
    expect(isAuthEndpoint('/auth/login')).toBe(true);
    expect(isAuthEndpoint('/auth/signup')).toBe(true);
    expect(isAuthEndpoint('auth/login?next=/predict')).toBe(true);
  });

  it('does not treat other routes as auth endpoints', () => {
    expect(isAuthEndpoint('/predict/batch')).toBe(false);
    expect(isAuthEndpoint('/chat/sessions')).toBe(false);
    expect(isAuthEndpoint(undefined)).toBe(false);
  });
});

describe('apiClient 401 handling', () => {
  it('keeps the form state intact for failed login (no logout/redirect)', async () => {
    useAuthStore.getState().setSession('token-1', { username: 'alice' });
    const redirect = vi.spyOn(navigation, 'redirect').mockImplementation(() => {});
    rejectWith401('/auth/login');

    await expect(apiClient.post('/auth/login', {})).rejects.toThrow('Unauthorized');

    expect(redirect).not.toHaveBeenCalled();
    expect(getAuthToken()).toBe('token-1');
    expect(useAuthStore.getState().token).toBe('token-1');
  });

  it('logs out and redirects on 401 from a protected endpoint', async () => {
    useAuthStore.getState().setSession('token-2', { username: 'alice' });
    const redirect = vi.spyOn(navigation, 'redirect').mockImplementation(() => {});
    rejectWith401('/predict/history');

    await expect(apiClient.get('/predict/history')).rejects.toThrow('Unauthorized');

    expect(redirect).toHaveBeenCalledWith('/login');
    expect(getAuthToken()).toBeNull();
    expect(useAuthStore.getState().token).toBeNull();
  });
});
