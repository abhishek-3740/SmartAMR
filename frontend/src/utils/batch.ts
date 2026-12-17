import type { BatchPredictionResponse } from '../types';

// Stable identity for a batch prediction run. Newer backend responses include
// batch_id; fall back to sorted organism keys for older payloads.
export const predictionBatchKey = (result: BatchPredictionResponse): string => {
  if (result.batch_id) return result.batch_id;
  return Object.keys(result.results).sort().join('|');
};
