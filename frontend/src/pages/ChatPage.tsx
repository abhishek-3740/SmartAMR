import React, { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { Send, MessageSquare, Plus, Trash2, Bot, User as UserIcon, Stethoscope } from 'lucide-react';
import { Layout } from '../components/Layout';
import { Button } from '../components/common/Button';
import { Alert } from '../components/common/Alert';
import { useChat } from '../hooks/useChat';
import { usePredictionStore } from '../store/predictionStore';
import { predictionBatchKey } from '../utils/batch';
import { clsx, formatDate } from '../utils/format';

export const ChatPage: React.FC = () => {
  const navigate = useNavigate();
  const [input, setInput] = useState('');
  const endRef = useRef<HTMLDivElement>(null);
  const startingRef = useRef(false);

  const result = usePredictionStore((s) => s.result);
  const {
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
  } = useChat();

  // Load the sidebar history once.
  useEffect(() => {
    fetchSessions();
  }, [fetchSessions]);

  // Auto-open a session only once for a fresh prediction batch. Deleting a
  // session or viewing a past session never sets this pending flag, so it
  // cannot recreate the deleted/undesired session. `startingRef` also guards
  // against React StrictMode double-invoking the effect.
  useEffect(() => {
    if (!result || sessionId !== null || !pendingStartBatchId) return;
    if (pendingStartBatchId !== predictionBatchKey(result)) return;
    if (startingRef.current) return;

    startingRef.current = true;
    // Consume the pending flag before the request so a remount cannot duplicate
    // the session. If starting fails the error is shown and pending stays clear.
    setPendingStartBatchId(null);
    startSession(result)
      .then((startedId) => {
        startingRef.current = false;
        if (startedId) fetchSessions();
      })
      .catch(() => {
        startingRef.current = false;
      });
  }, [
    result,
    sessionId,
    pendingStartBatchId,
    setPendingStartBatchId,
    startSession,
    fetchSessions,
  ]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isSending]);

  const handleSend = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const content = input.trim();
    if (!content || isSending || !sessionId) return;
    setInput('');
    const ok = await sendMessage(content);
    if (!ok) {
      // Restore the text so the user can retry without duplicate messages.
      setInput(content);
    }
  };

  const hasActiveChat = sessionId !== null;

  return (
    <Layout>
      <div className="max-w-6xl mx-auto">
        <div className="mb-6">
          <h1 className="text-3xl font-bold text-white">AMR Clinical Co-pilot</h1>
          <p className="text-gray-400 mt-2">
            An AI assistant grounded in your prediction results and retrieved reference evidence.
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          {/* Sessions sidebar */}
          <aside className="lg:col-span-1">
            <div className="bg-night-900 rounded-2xl border border-night-700 overflow-hidden">
              <div className="px-4 py-3 border-b border-night-700 flex items-center justify-between">
                <span className="font-semibold text-gray-200 text-sm">Past sessions</span>
                <button
                  onClick={() => navigate('/predict')}
                  className="text-primary-400 hover:text-primary-300"
                  title="New analysis"
                >
                  <Plus size={18} />
                </button>
              </div>
              <div className="max-h-[28rem] overflow-y-auto divide-y divide-night-700/60">
                {sessions.length === 0 ? (
                  <p className="px-4 py-6 text-sm text-gray-400 text-center">No sessions yet</p>
                ) : (
                  sessions.map((s) => (
                    <div
                      key={s.id}
                      className={clsx(
                        'flex items-start gap-2 px-3 py-3 cursor-pointer hover:bg-night-800 group transition-colors',
                        s.id === sessionId && 'bg-primary-500/10'
                      )}
                      onClick={() => openSession(s.id)}
                    >
                      <MessageSquare size={16} className="mt-0.5 text-gray-500 shrink-0" />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-gray-200 truncate">
                          {s.title || 'AMR Chat'}
                        </p>
                        <p className="text-xs text-gray-500">{formatDate(s.created_at)}</p>
                      </div>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          deleteSession(s.id);
                        }}
                        className="opacity-100 lg:opacity-0 lg:group-hover:opacity-100 focus-visible:opacity-100 p-1 -m-1 text-gray-500 hover:text-red-400 transition-opacity"
                        title="Delete session"
                        aria-label="Delete session"
                      >
                        <Trash2 size={15} />
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>
          </aside>

          {/* Chat panel */}
          <section className="lg:col-span-3">
            <div className="bg-night-900 rounded-2xl border border-night-700 flex flex-col h-[36rem]">
              <div className="flex-1 overflow-y-auto p-4 space-y-4 bg-night-950/40">
                {!hasActiveChat && !isLoading ? (
                  <div className="flex flex-col items-center justify-center h-full text-center px-6">
                    <Stethoscope size={48} className="text-night-600 mb-4" />
                    <h3 className="text-lg font-semibold text-gray-200 mb-2">
                      No active conversation
                    </h3>
                    <p className="text-gray-400 max-w-sm mb-5">
                      Run an AMR prediction to start a new co-pilot session, or open a past session
                      from the list.
                    </p>
                    {result ? (
                      <Button
                        onClick={async () => {
                          const startId = await startSession(result);
                          if (startId) fetchSessions();
                        }}
                        disabled={isLoading}
                      >
                        Start session for current prediction
                      </Button>
                    ) : (
                      <Button onClick={() => navigate('/predict')}>Start a new analysis</Button>
                    )}
                  </div>
                ) : (
                  <>
                    {messages.map((msg, idx) => (
                      <div
                        key={`${idx}-${msg.role}`}
                        className={clsx('flex gap-3', msg.role === 'user' ? 'justify-end' : 'justify-start')}
                      >
                        {msg.role === 'assistant' && (
                          <div className="w-8 h-8 rounded-full bg-primary-500/15 text-primary-300 ring-1 ring-inset ring-primary-500/30 flex items-center justify-center shrink-0">
                            <Bot size={18} />
                          </div>
                        )}
                        <div
                          className={clsx(
                            'max-w-md rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap',
                            msg.role === 'user'
                              ? 'bg-primary-500 text-night-950 font-medium rounded-br-sm shadow-glow-sm'
                              : 'bg-night-800 border border-night-700 text-gray-100 rounded-bl-sm'
                          )}
                        >
                          {msg.content}
                        </div>
                        {msg.role === 'user' && (
                          <div className="w-8 h-8 rounded-full bg-night-700 text-gray-300 flex items-center justify-center shrink-0">
                            <UserIcon size={18} />
                          </div>
                        )}
                      </div>
                    ))}

                    {isSending && (
                      <div className="flex gap-3 justify-start">
                        <div className="w-8 h-8 rounded-full bg-primary-500/15 text-primary-300 ring-1 ring-inset ring-primary-500/30 flex items-center justify-center shrink-0">
                          <Bot size={18} />
                        </div>
                        <div className="bg-night-800 border border-night-700 rounded-2xl rounded-bl-sm px-4 py-3">
                          <div className="flex gap-1">
                            <span className="w-2 h-2 bg-primary-400 rounded-full animate-bounce" />
                            <span className="w-2 h-2 bg-primary-400 rounded-full animate-bounce [animation-delay:0.15s]" />
                            <span className="w-2 h-2 bg-primary-400 rounded-full animate-bounce [animation-delay:0.3s]" />
                          </div>
                        </div>
                      </div>
                    )}
                    <div ref={endRef} />
                  </>
                )}
              </div>

              <div className="border-t border-night-700 p-4 bg-night-900 rounded-b-2xl">
                {error && <Alert type="error" message={error} className="mb-3" />}
                <form onSubmit={handleSend} className="flex gap-2">
                  <input
                    type="text"
                    placeholder={
                      hasActiveChat ? 'Ask about resistance, antibiotics, or risk factors…' : 'Start a session first'
                    }
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    disabled={!hasActiveChat || isSending || isLoading}
                    className="flex-1 px-4 py-2.5 bg-night-800 border border-night-600 rounded-xl text-gray-100 placeholder:text-gray-500 focus:outline-none focus:ring-2 focus:ring-primary-500/50 focus:border-primary-500 disabled:bg-night-850 disabled:text-gray-500"
                  />
                  <Button
                    type="submit"
                    disabled={!hasActiveChat || !input.trim() || isSending || isLoading}
                  >
                    <Send size={18} />
                  </Button>
                </form>
              </div>
            </div>
          </section>
        </div>
      </div>
    </Layout>
  );
};
