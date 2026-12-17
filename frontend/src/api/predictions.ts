import { apiClient, AI_REQUEST_TIMEOUT_MS } from './client';
import type {
  PredictionRequest,
  PredictionResult,
  BatchPredictionRequest,
  BatchPredictionResponse,
  SavedPredictionItem,
  LatestPredictionResponse,
} from '../types';

export const predictionApi = {
  // POST /predict/ → single bacterial species.
  predict: (data: PredictionRequest): Promise<PredictionResult> =>
    apiClient.post<PredictionResult>('/predict/', data, { timeout: AI_REQUEST_TIMEOUT_MS }),

  // POST /predict/batch → same patient, multiple species.
  batchPredict: (data: BatchPredictionRequest): Promise<BatchPredictionResponse> =>
    apiClient.post<BatchPredictionResponse>('/predict/batch', data, {
      timeout: AI_REQUEST_TIMEOUT_MS,
    }),

  // GET /predict/history/latest → restore most recent saved prediction after reload.
  getLatest: (): Promise<LatestPredictionResponse> =>
    apiClient.get<LatestPredictionResponse>('/predict/history/latest'),

  // GET /predict/history → recent saved predictions for the current user.
  getHistory: (limit = 20): Promise<SavedPredictionItem[]> =>
    apiClient.get<SavedPredictionItem[]>('/predict/history', { params: { limit } }),
};
