import { create } from 'zustand';
import type { BatchPredictionResponse, PatientProfile } from '../types';

interface PredictionState {
  // The patient profile + organisms used for the most recent run (kept so the
  // Results page can show a summary).
  profile: PatientProfile | null;
  organisms: string[];
  result: BatchPredictionResponse | null;
  isLoading: boolean;
  error: string | null;
  setResult: (
    profile: PatientProfile | null,
    organisms: string[],
    result: BatchPredictionResponse
  ) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  reset: () => void;
}

export const usePredictionStore = create<PredictionState>((set) => ({
  profile: null,
  organisms: [],
  result: null,
  isLoading: false,
  error: null,
  setResult: (profile, organisms, result) =>
    set({ profile, organisms, result, error: null }),
  setLoading: (isLoading) => set({ isLoading }),
  setError: (error) => set({ error }),
  reset: () =>
    set({ profile: null, organisms: [], result: null, isLoading: false, error: null }),
}));
