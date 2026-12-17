import axios, { AxiosError } from 'axios';
import type { AxiosInstance, AxiosRequestConfig } from 'axios';
import { getAuthToken } from '../utils/auth';
import { useAuthStore } from '../store/authStore';

const configuredUrl = (import.meta.env.VITE_API_URL || '').trim();
// In development fall back to the local FastAPI server; in production require
// VITE_API_URL to be set at build time (empty baseURL means same-origin).
const API_URL =
  configuredUrl || (import.meta.env.DEV ? 'http://localhost:8000' : '');
const parsedTimeout = parseInt(import.meta.env.VITE_API_TIMEOUT || '30000', 10);
const API_TIMEOUT = Number.isFinite(parsedTimeout) && parsedTimeout > 0 ? parsedTimeout : 30000;

// ML prediction + RAG/LLM generation can legitimately take over a minute,
// so those endpoints override the default short request timeout.
export const AI_REQUEST_TIMEOUT_MS = 180000;

export const isAuthEndpoint = (url?: string): boolean => {
  if (!url) return false;
  const path = url.split('?')[0];
  return /(^|\/)auth\/(login|signup)(\/|$)/.test(path);
};

// Wrapper so tests can stub navigation (jsdom does not implement navigation).
export const navigation = {
  redirect: (path: string): void => {
    window.location.href = path;
  },
};

class ApiClient {
  private client: AxiosInstance;

  constructor() {
    this.client = axios.create({
      baseURL: API_URL,
      timeout: API_TIMEOUT,
      headers: {
        'Content-Type': 'application/json',
      },
    });

    // Add request interceptor for auth token
    this.client.interceptors.request.use(
      (config) => {
        const token = getAuthToken();
        if (token) {
          config.headers.Authorization = `Bearer ${token}`;
        }
        return config;
      },
      (error) => {
        return Promise.reject(error);
      }
    );

    // Add response interceptor for error handling
    this.client.interceptors.response.use(
      (response) => response,
      (error: AxiosError) => {
        const status = error.response?.status;
        const requestUrl = error.config?.url;
        // Auth endpoint 401s (bad login credentials) must be shown inline on
        // the login form instead of triggering a global redirect that wipes it.
        if (status === 401 && !isAuthEndpoint(requestUrl)) {
          useAuthStore.getState().logout();
          if (typeof window !== 'undefined') {
            const pathname = window.location.pathname;
            if (pathname !== '/login' && pathname !== '/signup') {
              navigation.redirect('/login');
            }
          }
        }
        return Promise.reject(error);
      }
    );
  }

  get instance(): AxiosInstance {
    return this.client;
  }

  async get<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
    const response = await this.client.get<T>(url, config);
    return response.data;
  }

  async post<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
    const response = await this.client.post<T>(url, data, config);
    return response.data;
  }

  async put<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
    const response = await this.client.put<T>(url, data, config);
    return response.data;
  }

  async patch<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
    const response = await this.client.patch<T>(url, data, config);
    return response.data;
  }

  async delete<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
    const response = await this.client.delete<T>(url, config);
    return response.data;
  }
}

export const apiClient = new ApiClient();
