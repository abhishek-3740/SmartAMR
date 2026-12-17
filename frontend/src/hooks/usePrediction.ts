import { predictionApi } from '../api/predictions';
import { useChatStore } from '../store/chatStore';
import { usePredictionStore } from '../store/predictionStore';
import { handleApiError } from '../utils/errors';
import { predictionBatchKey } from '../utils/batch';
import type { BatchPredictionResponse, PatientProfile } from '../types';

export const usePrediction = () => {
  const { profile, organisms, result, isLoading, error, setResult, setLoading, setError, reset } =
    usePredictionStore();

  // Always uses /predict/batch so 1..N organisms share one code path; the chat
  // co-pilot also expects the batch-shaped { results: { ... } } context.
  const predict = async (
    patientProfile: PatientProfile,
    species: string[]
  ): Promise<BatchPredictionResponse | null> => {
    setLoading(true);
    setError(null);
    try {
      const res = await predictionApi.batchPredict({
        ...patientProfile,
        souches_list: species,
      });
      // Flag this fresh batch as eligible for one-time chat auto-start and drop
      // the previous chat session so the new case starts clean.
      useChatStore.getState().prepareForNewPrediction(predictionBatchKey(res));
      setResult(patientProfile, species, res);
      return res;
    } catch (err) {
      setError(handleApiError(err));
      return null;
    } finally {
      setLoading(false);
    }
  };

  return { profile, organisms, result, isLoading, error, predict, reset };
};
