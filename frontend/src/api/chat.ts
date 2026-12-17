import { apiClient, AI_REQUEST_TIMEOUT_MS } from './client';
import type {
  ChatRequest,
  ChatResponse,
  ChatHistoryResponse,
  BatchPredictionResponse,
} from '../types';

export const chatApi = {
  // POST /chat/start → requires prediction_context (the /predict/batch response).
  start: (predictionContext: BatchPredictionResponse): Promise<ChatResponse> =>
    apiClient.post<ChatResponse>(
      '/chat/start',
      {
        prediction_context: predictionContext,
      } satisfies ChatRequest,
      { timeout: AI_REQUEST_TIMEOUT_MS }
    ),

  // POST /chat/message → follow-up; history is loaded server-side from session_id.
  sendMessage: (sessionId: number, message: string): Promise<ChatResponse> =>
    apiClient.post<ChatResponse>(
      '/chat/message',
      {
        session_id: sessionId,
        message,
      } satisfies ChatRequest,
      { timeout: AI_REQUEST_TIMEOUT_MS }
    ),

  // GET /chat/sessions → list of past sessions for the current user.
  getSessions: (): Promise<ChatHistoryResponse> =>
    apiClient.get<ChatHistoryResponse>('/chat/sessions'),

  // GET /chat/sessions/{id} → full message history for a session.
  getSession: (sessionId: number): Promise<ChatResponse> =>
    apiClient.get<ChatResponse>(`/chat/sessions/${sessionId}`),

  // DELETE /chat/sessions/{id}
  deleteSession: (sessionId: number): Promise<{ message: string }> =>
    apiClient.delete<{ message: string }>(`/chat/sessions/${sessionId}`),
};
