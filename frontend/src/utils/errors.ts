import { AxiosError } from 'axios';

export const getApiErrorStatus = (error: unknown): number | undefined => {
  if (error instanceof AxiosError) {
    return error.response?.status;
  }
  return undefined;
};

// Normalize any thrown value into a user-facing message. FastAPI returns
// validation/HTTP errors as { detail: string } (or a list of detail objects).
export const handleApiError = (error: unknown): string => {
  if (error instanceof AxiosError) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;

    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      // Pydantic validation errors: [{ loc, msg, ... }]
      const first = detail[0] as { msg?: string } | undefined;
      if (first?.msg) return first.msg;
    }
    if (error.code === 'ECONNABORTED') return 'The request timed out. Please try again.';
    if (!error.response) return 'Cannot reach the server. Check your connection and try again.';
    return error.response.statusText || error.message;
  }

  if (error instanceof Error) return error.message;
  return 'An unexpected error occurred.';
};
