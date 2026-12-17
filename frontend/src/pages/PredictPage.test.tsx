import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { PredictPage } from './PredictPage';

const mocks = vi.hoisted(() => ({
  predict: vi.fn(),
}));

vi.mock('../hooks/usePrediction', () => ({
  usePrediction: () => ({
    isLoading: false,
    error: null,
    predict: mocks.predict,
  }),
}));

const renderPage = () =>
  render(
    <MemoryRouter>
      <PredictPage />
    </MemoryRouter>
  );

beforeEach(() => {
  mocks.predict.mockReset();
});

describe('PredictPage', () => {
  it('shows friendly species labels and sends canonical lowercase keys', async () => {
    mocks.predict.mockResolvedValue({ results: {}, batch_id: 'b1' });
    const user = userEvent.setup();
    renderPage();

    expect(screen.getByRole('button', { name: 'Escherichia coli' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Klebsiella pneumoniae' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'escherichia coli' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Klebsiella pneumoniae' }));
    await user.click(screen.getByRole('button', { name: /Run AMR Prediction/ }));

    expect(mocks.predict).toHaveBeenCalledTimes(1);
    const [sentProfile, sentSpecies] = mocks.predict.mock.calls[0];
    expect(sentProfile.age).toBe(45);
    expect(sentSpecies).toEqual(['escherichia coli', 'klebsiella pneumoniae']);
  });

  it('blocks submission when age is out of range', async () => {
    renderPage();

    const ageInput = screen.getByLabelText('Age');
    fireEvent.change(ageInput, { target: { value: '150' } });
    await userEvent.setup().click(screen.getByRole('button', { name: /Run AMR Prediction/ }));

    expect(screen.getByText('Age must be a whole number between 0 and 120.')).toBeInTheDocument();
    expect(mocks.predict).not.toHaveBeenCalled();
  });

  it('blocks submission when the age field is cleared', async () => {
    renderPage();

    fireEvent.change(screen.getByLabelText('Age'), { target: { value: '' } });
    await userEvent.setup().click(screen.getByRole('button', { name: /Run AMR Prediction/ }));

    expect(screen.getByText('Age must be a whole number between 0 and 120.')).toBeInTheDocument();
    expect(mocks.predict).not.toHaveBeenCalled();
  });
});
