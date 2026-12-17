import { useCallback, useRef } from 'react';
import { chatApi } from '../api/chat';
import { useChatStore } from '../store/chatStore';
import { handleApiError } from '../utils/errors';
import type { BatchPredictionResponse } from '../types';

export const useChat = () => {
  const {
    sessionId,
    messages,
    sessions,
    pendingStartBatchId,
    isLoading,
    isSending,
    error,
    setSession,
    addMessage,
    setMessages,
    setSessions,
    setPendingStartBatchId,
    setLoading,
    setSending,
    setError,
    reset,
  } = useChatStore();

  // Sequence guard so stale async responses do not overwrite a newer selection.
  const requestSeq = useRef(0);

  // Open a brand-new session seeded with the batch prediction result.
  const startSession = useCallback(
    async (context: BatchPredictionResponse) => {
      const seq = ++requestSeq.current;
      setLoading(true);
      setError(null);
      try {
        const res = await chatApi.start(context);
        if (seq === requestSeq.current) {
          setSession(res.session_id, res.history);
        }
        return res.session_id;
      } catch (err) {
        if (seq === requestSeq.current) {
          useChatStore.getState().setPendingStartBatchId(null);
          setError(handleApiError(err));
        }
        return null;
      } finally {
        if (seq === requestSeq.current) {
          setLoading(false);
        }
      }
    },
    [setSession, setLoading, setError]
  );

  // Re-open a past session by id (prediction context lives server-side).
  const openSession = useCallback(
    async (id: number) => {
      const seq = ++requestSeq.current;
      setLoading(true);
      setError(null);
      try {
        const res = await chatApi.getSession(id);
        if (seq === requestSeq.current) {
          setSession(res.session_id, res.history);
        }
        return res.session_id;
      } catch (err) {
        if (seq === requestSeq.current) {
          setError(handleApiError(err));
        }
        return null;
      } finally {
        if (seq === requestSeq.current) {
          setLoading(false);
        }
      }
    },
    [setSession, setLoading, setError]
  );

  const sendMessage = useCallback(
    async (content: string): Promise<boolean> => {
      const trimmed = content.trim();
      const snapshot = useChatStore.getState();
      if (!trimmed || !snapshot.sessionId || snapshot.isSending) return false;

      const activeSessionId = snapshot.sessionId;
      const previousMessages = snapshot.messages;

      // Optimistically show the user's message; on failure restore the previous
      // list so nothing unpersisted remains (and the caller can retry safely).
      addMessage({ role: 'user', content: trimmed });
      setSending(true);
      setError(null);
      try {
        const res = await chatApi.sendMessage(activeSessionId, trimmed);
        const current = useChatStore.getState();
        if (current.sessionId === activeSessionId) {
          setMessages(res.history);
        }
        return true;
      } catch (err) {
        const current = useChatStore.getState();
        if (current.sessionId === activeSessionId) {
          setMessages(previousMessages);
          setError(handleApiError(err));
        }
        return false;
      } finally {
        setSending(false);
      }
    },
    [addMessage, setMessages, setSending, setError]
  );

  const fetchSessions = useCallback(async () => {
    try {
      const res = await chatApi.getSessions();
      setSessions(res.sessions);
    } catch (err) {
      setError(handleApiError(err));
    }
  }, [setSessions, setError]);

  const deleteSession = useCallback(
    async (id: number) => {
      try {
        await chatApi.deleteSession(id);
        const res = await chatApi.getSessions();
        setSessions(res.sessions);
        const current = useChatStore.getState();
        if (current.sessionId === id) {
          // Clear only the active session; pending auto-start is consumed/cleared
          // so deleting a session never recreates it.
          useChatStore.getState().clearActiveSession();
        }
      } catch (err) {
        setError(handleApiError(err));
      }
    },
    [setSessions, setError]
  );

  return {
    sessionId,
    messages,
    sessions,
    pendingStartBatchId,
    isLoading,
    isSending,
    error,
    startSession,
    openSession,
    sendMessage,
    fetchSessions,
    deleteSession,
    setPendingStartBatchId,
    reset,
  };
};
