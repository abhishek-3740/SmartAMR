import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AxiosError } from 'axios';
import { ResultsPage } from './ResultsPage';
import { usePredictionStore } from '../store/predictionStore';
import { useChatStore } from '../store/chatStore';
import type { LatestPredictionResponse, PredictionResult } from '../types';

const mocks = vi.hoisted(() => ({
  getLatest: vi.fn(),
}));

vi.mock('../api/predictions', () => ({
  predictionApi: {
    getLatest: mocks.getLatest,
  },
}));

const sampleResult: PredictionResult = {
  prediction: 'Resistant',
  confidence: 0.87,
  explanation: 'Evidence-based explanation from the RAG pipeline.',
  top_features: { 'num__age': 0.4, 'cat__souches_escherichia coli': 0.2 },
  suggestions: ['Meropenem (IPM)'],
  antibiotic_predictions: { IPM: 'Susceptible', AMC: 'Resistant' },
  antibiotic_confidences: { IPM: 0.9, AMC: 0.7 },
  sources: ['WHO AMR Fact Sheet — https://www.who.int/news-room/fact-sheets/detail/antimicrobial-resistance'],
};

const profile = {
  age: 45,
  gender: 1 as const,
  month: 6,
  infection_freq: 0,
  diabetes: 0 as const,
  hypertension: 0 as const,
  hospital_before: 0 as const,
};

const renderPage = () =>
  render(
    <MemoryRouter initialEntries={['/results']}>
      <ResultsPage />
    </MemoryRouter>
  );

beforeEach(() => {
  mocks.getLatest.mockReset();
  usePredictionStore.getState().reset();
  useChatStore.getState().reset();
});

describe('ResultsPage', () => {
  it('renders stored results with species label, sources and prepares chat', async () => {
    usePredictionStore.getState().setResult(profile, ['escherichia coli'], {
      results: { 'escherichia coli': sampleResult },
      batch_id: 'batch-abc',
    });

    const user = userEvent.setup();
    renderPage();

    expect(screen.getByText('Escherichia coli')).toBeInTheDocument();
    expect(screen.getByText(/Evidence sources/)).toBeInTheDocument();
    expect(screen.getByText(/WHO AMR Fact Sheet/)).toBeInTheDocument();
    expect(screen.queryByText('escherichia coli')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Discuss with AI Co-pilot/ }));
    expect(useChatStore.getState().pendingStartBatchId).toBe('batch-abc');
  });

  it('restores the latest saved prediction when the store is empty', async () => {
    const latest: LatestPredictionResponse = {
      batch_id: 'batch-latest',
      profile,
      created_at: '2026-01-02T03:04:05',
      results: { 'klebsiella pneumoniae': { ...sampleResult, prediction: 'Susceptible' } },
    };
    mocks.getLatest.mockResolvedValue(latest);

    renderPage();

    await waitFor(() => {
      expect(screen.getByText('Klebsiella pneumoniae')).toBeInTheDocument();
    });
    expect(mocks.getLatest).toHaveBeenCalledTimes(1);
    expect(usePredictionStore.getState().result?.batch_id).toBe('batch-latest');
    expect(usePredictionStore.getState().profile?.age).toBe(45);
  });

  it('shows the empty state when no saved prediction exists (404)', async () => {
    const notFound = Object.assign(new AxiosError('Not Found'), {
      response: { status: 404 },
    });
    mocks.getLatest.mockRejectedValue(notFound);

    renderPage();

    await waitFor(() => {
      expect(screen.getByText('No results yet')).toBeInTheDocument();
    });
    expect(screen.queryByText(/Cannot reach the server/)).not.toBeInTheDocument();
  });
});
