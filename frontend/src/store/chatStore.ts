import { create } from 'zustand';
import type { ChatMessage, ChatSessionSummary } from '../types';

interface ChatState {
  sessionId: number | null;
  messages: ChatMessage[];
  sessions: ChatSessionSummary[];
  // Batch prediction id waiting for a chat session to be auto-started once.
  pendingStartBatchId: string | null;
  isLoading: boolean; // request in flight (start / load history)
  isSending: boolean; // assistant is replying
  error: string | null;
  setSession: (sessionId: number, messages: ChatMessage[]) => void;
  setMessages: (messages: ChatMessage[]) => void;
  addMessage: (message: ChatMessage) => void;
  setSessions: (sessions: ChatSessionSummary[]) => void;
  setPendingStartBatchId: (batchId: string | null) => void;
  prepareForNewPrediction: (batchId: string) => void;
  clearActiveSession: () => void;
  setLoading: (loading: boolean) => void;
  setSending: (sending: boolean) => void;
  setError: (error: string | null) => void;
  reset: () => void;
}

export const useChatStore = create<ChatState>((set) => ({
  sessionId: null,
  messages: [],
  sessions: [],
  pendingStartBatchId: null,
  isLoading: false,
  isSending: false,
  error: null,
  setSession: (sessionId, messages) =>
    set({ sessionId, messages, pendingStartBatchId: null, error: null }),
  setMessages: (messages) => set({ messages }),
  addMessage: (message) => set((state) => ({ messages: [...state.messages, message] })),
  setSessions: (sessions) => set({ sessions }),
  setPendingStartBatchId: (pendingStartBatchId) => set({ pendingStartBatchId }),
  prepareForNewPrediction: (batchId) =>
    set({
      sessionId: null,
      messages: [],
      pendingStartBatchId: batchId,
      isLoading: false,
      isSending: false,
      error: null,
    }),
  clearActiveSession: () =>
    set({
      sessionId: null,
      messages: [],
      pendingStartBatchId: null,
      isLoading: false,
      isSending: false,
      error: null,
    }),
  setLoading: (isLoading) => set({ isLoading }),
  setSending: (isSending) => set({ isSending }),
  setError: (error) => set({ error }),
  reset: () =>
    set({
      sessionId: null,
      messages: [],
      sessions: [],
      pendingStartBatchId: null,
      isLoading: false,
      isSending: false,
      error: null,
    }),
}));
