import { beforeEach, describe, expect, it } from 'vitest';
import { useAuthStore } from './authStore';
import { useChatStore } from './chatStore';
import { usePredictionStore } from './predictionStore';
import { getAuthToken } from '../utils/auth';

beforeEach(() => {
  localStorage.clear();
  useAuthStore.setState({
    user: null,
    token: null,
    isLoading: false,
    error: null,
  });
  useChatStore.getState().reset();
  usePredictionStore.getState().reset();
});

describe('authStore', () => {
  it('logging in clears chat and prediction state', () => {
    useChatStore.getState().prepareForNewPrediction('batch-1');
    useChatStore.getState().setSession(7, [{ role: 'user', content: 'hello' }]);
    usePredictionStore.setState({ organisms: ['escherichia coli'] });

    useAuthStore.getState().setSession('token-a', { username: 'alice' });

    expect(getAuthToken()).toBe('token-a');
    expect(useAuthStore.getState().user?.username).toBe('alice');
    expect(useChatStore.getState().sessionId).toBeNull();
    expect(useChatStore.getState().messages).toEqual([]);
    expect(useChatStore.getState().pendingStartBatchId).toBeNull();
    expect(usePredictionStore.getState().organisms).toEqual([]);
  });

  it('logout removes the token and resets user data', () => {
    useAuthStore.getState().setSession('token-b', { username: 'bob' });
    useChatStore.getState().setSession(3, [{ role: 'assistant', content: 'hi' }]);
    usePredictionStore.setState({ organisms: ['proteus mirabilis'] });

    useAuthStore.getState().logout();

    expect(getAuthToken()).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
    expect(useAuthStore.getState().token).toBeNull();
    expect(useChatStore.getState().sessionId).toBeNull();
    expect(useChatStore.getState().messages).toEqual([]);
    expect(usePredictionStore.getState().organisms).toEqual([]);
  });
});

describe('chatStore', () => {
  it('prepareForNewPrediction resets the active session and queues one auto-start', () => {
    useChatStore.getState().setSession(5, [{ role: 'user', content: 'old' }]);
    useChatStore.getState().prepareForNewPrediction('batch-new');

    const state = useChatStore.getState();
    expect(state.sessionId).toBeNull();
    expect(state.messages).toEqual([]);
    expect(state.pendingStartBatchId).toBe('batch-new');
  });

  it('clearActiveSession also clears any pending auto-start', () => {
    useChatStore.getState().prepareForNewPrediction('batch-new');
    useChatStore.getState().setSession(9, [{ role: 'assistant', content: 'ok' }]);
    expect(useChatStore.getState().pendingStartBatchId).toBeNull();

    useChatStore.getState().prepareForNewPrediction('batch-2');
    useChatStore.getState().clearActiveSession();

    expect(useChatStore.getState().sessionId).toBeNull();
    expect(useChatStore.getState().messages).toEqual([]);
    expect(useChatStore.getState().pendingStartBatchId).toBeNull();
  });
});

describe('predictionStore', () => {
  it('supports restoring a saved prediction without a patient profile', () => {
    usePredictionStore.getState().setResult(null, ['escherichia coli'], {
      results: {},
      batch_id: 'restored',
    });
    expect(usePredictionStore.getState().profile).toBeNull();
    expect(usePredictionStore.getState().result?.batch_id).toBe('restored');
    expect(usePredictionStore.getState().organisms).toEqual(['escherichia coli']);
  });
});
