import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { SignupPage } from './SignupPage';

const mocks = vi.hoisted(() => ({
  signup: vi.fn(),
  setError: vi.fn(),
}));

vi.mock('../hooks/useAuth', () => ({
  useAuth: () => ({
    signup: mocks.signup,
    isLoading: false,
    error: null,
    setError: mocks.setError,
  }),
}));

const renderPage = () =>
  render(
    <MemoryRouter>
      <SignupPage />
    </MemoryRouter>
  );

beforeEach(() => {
  mocks.signup.mockReset();
  mocks.setError.mockReset();
});

describe('SignupPage validation', () => {
  it('clears stale auth errors on mount', () => {
    renderPage();
    expect(mocks.setError).toHaveBeenCalledWith(null);
  });

  it('rejects passwords longer than 72 UTF-8 bytes even when character count is small', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText('Username'), 'dr.smith');
    // 37 × 'é' = 37 characters but 74 UTF-8 bytes.
    const longPassword = 'é'.repeat(37);
    await user.type(screen.getByLabelText('Password'), longPassword);
    await user.type(screen.getByLabelText('Confirm Password'), longPassword);
    await user.click(screen.getByRole('button', { name: 'Create Account' }));

    expect(screen.getByText('Password must be at most 72 UTF-8 bytes')).toBeInTheDocument();
    expect(mocks.signup).not.toHaveBeenCalled();
  });

  it('rejects mismatched passwords', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText('Username'), 'dr.smith');
    await user.type(screen.getByLabelText('Password'), 'secret12');
    await user.type(screen.getByLabelText('Confirm Password'), 'secret13');
    await user.click(screen.getByRole('button', { name: 'Create Account' }));

    expect(screen.getByText('Passwords do not match')).toBeInTheDocument();
    expect(mocks.signup).not.toHaveBeenCalled();
  });

  it('submits trimmed username and valid password', async () => {
    mocks.signup.mockResolvedValue(true);
    const user = userEvent.setup();
    renderPage();

    await user.type(screen.getByLabelText('Username'), '  dr.smith  ');
    await user.type(screen.getByLabelText('Password'), 'secret12');
    await user.type(screen.getByLabelText('Confirm Password'), 'secret12');
    await user.click(screen.getByRole('button', { name: 'Create Account' }));

    expect(mocks.signup).toHaveBeenCalledWith('dr.smith', 'secret12');
  });
});
