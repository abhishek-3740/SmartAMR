import { useEffect } from 'react';
import { useAuthStore } from '../store/authStore';
import { authApi } from '../api/auth';
import { handleApiError } from '../utils/errors';

export const useAuth = () => {
  const { user, token, isLoading, error, setSession, setLoading, setError, logout } =
    useAuthStore();

  const login = async (username: string, password: string): Promise<boolean> => {
    setLoading(true);
    setError(null);
    try {
      const res = await authApi.login({ username, password });
      setSession(res.access_token, { username });
      return true;
    } catch (err) {
      setError(handleApiError(err));
      return false;
    } finally {
      setLoading(false);
    }
  };

  // Backend signup does not return a token → register, then log in.
  const signup = async (username: string, password: string): Promise<boolean> => {
    setLoading(true);
    setError(null);
    try {
      await authApi.signup({ username, password });
      const res = await authApi.login({ username, password });
      setSession(res.access_token, { username });
      return true;
    } catch (err) {
      setError(handleApiError(err));
      return false;
    } finally {
      setLoading(false);
    }
  };

  return {
    user,
    token,
    isLoading,
    error,
    isAuthenticated: !!token,
    login,
    signup,
    logout,
    setError,
  };
};

export const useAuthInit = () => {
  const hydrate = useAuthStore((s) => s.hydrate);
  useEffect(() => {
    hydrate();
  }, [hydrate]);
};
