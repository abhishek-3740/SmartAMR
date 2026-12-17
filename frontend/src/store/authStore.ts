import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { User } from '../types';
import { getAuthToken, removeAuthToken, setAuthToken } from '../utils/auth';
import { useChatStore } from './chatStore';
import { usePredictionStore } from './predictionStore';

interface AuthState {
  user: User | null;
  token: string | null;
  isLoading: boolean;
  error: string | null;
  setSession: (token: string, user: User) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  logout: () => void;
  hydrate: () => void;
}

const clearUserData = () => {
  useChatStore.getState().reset();
  usePredictionStore.getState().reset();
};

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      user: null,
      token: null,
      isLoading: false,
      error: null,
      setSession: (token, user) => {
        setAuthToken(token);
        clearUserData();
        set({ token, user, error: null });
      },
      setLoading: (isLoading) => set({ isLoading }),
      setError: (error) => set({ error }),
      logout: () => {
        removeAuthToken();
        clearUserData();
        set({ user: null, token: null, error: null });
      },
      // Keep the in-memory token in sync with localStorage (interceptor source).
      hydrate: () => {
        const token = getAuthToken();
        if (!token) {
          const current = useAuthStore.getState();
          if (current.token) {
            clearUserData();
          }
          set({ token: null, user: current.token ? null : current.user });
        } else {
          set({ token });
        }
      },
    }),
    {
      name: 'smartamr-auth',
      partialize: (state) => ({ token: state.token, user: state.user }),
    }
  )
);
