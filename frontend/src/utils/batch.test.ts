import { describe, expect, it } from 'vitest';
import { predictionBatchKey } from './batch';
import { speciesLabel } from '../constants';
import type { BatchPredictionResponse } from '../types';

const emptyResult = (): BatchPredictionResponse => ({ results: {} });

describe('predictionBatchKey', () => {
  it('prefers the backend batch_id when present', () => {
    expect(predictionBatchKey({ ...emptyResult(), batch_id: 'batch-123' })).toBe('batch-123');
  });

  it('falls back to a stable sorted organism key for older payloads', () => {
    expect(
      predictionBatchKey({
        results: {
          'escherichia coli': {
            prediction: 'Resistant',
            confidence: 0.8,
            explanation: '',
            top_features: {},
            suggestions: [],
            antibiotic_predictions: {},
            antibiotic_confidences: {},
          },
          'klebsiella pneumoniae': {
            prediction: 'Susceptible',
            confidence: 0.9,
            explanation: '',
            top_features: {},
            suggestions: [],
            antibiotic_predictions: {},
            antibiotic_confidences: {},
          },
        },
      })
    ).toBe('escherichia coli|klebsiella pneumoniae');
  });

  it('produces a different key for different batches', () => {
    const a: BatchPredictionResponse = { ...emptyResult(), batch_id: 'a' };
    const b: BatchPredictionResponse = { ...emptyResult(), batch_id: 'b' };
    expect(predictionBatchKey(a)).not.toBe(predictionBatchKey(b));
  });
});

describe('speciesLabel', () => {
  it('maps canonical lowercase species keys to display names', () => {
    expect(speciesLabel('escherichia coli')).toBe('Escherichia coli');
    expect(speciesLabel('KLEBSIELLA pneumoniae')).toBe('Klebsiella pneumoniae');
  });

  it('returns unknown input unchanged', () => {
    expect(speciesLabel('unknown species')).toBe('unknown species');
  });
});
