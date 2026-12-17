import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  MessageSquare,
  RotateCcw,
  ShieldCheck,
  ShieldAlert,
  Sparkles,
  BarChart3,
  BookOpen,
} from 'lucide-react';
import { Layout } from '../components/Layout';
import { Button } from '../components/common/Button';
import { Card, CardBody, CardHeader } from '../components/common/Card';
import { Alert } from '../components/common/Alert';
import { Loading } from '../components/common/Loading';
import { predictionApi } from '../api/predictions';
import { usePredictionStore } from '../store/predictionStore';
import { useChatStore } from '../store/chatStore';
import { clsx, formatPercent } from '../utils/format';
import { getApiErrorStatus, handleApiError } from '../utils/errors';
import { predictionBatchKey } from '../utils/batch';
import {
  antibioticLabel,
  GENDER_OPTIONS,
  MONTH_OPTIONS,
  CLINICAL_DISCLAIMER,
  speciesLabel,
} from '../constants';
import type { PatientProfile, PredictionResult } from '../types';

const yesNo = (v: number) => (v === 1 ? 'Yes' : 'No');
const labelFor = (opts: { value: number; label: string }[], v: number) =>
  opts.find((o) => o.value === v)?.label ?? String(v);

const PatientSummary: React.FC<{ profile: PatientProfile }> = ({ profile }) => {
  const items = [
    { label: 'Age', value: profile.age },
    { label: 'Gender', value: labelFor(GENDER_OPTIONS, profile.gender) },
    { label: 'Month', value: labelFor(MONTH_OPTIONS, profile.month) },
    { label: 'Prior infections', value: profile.infection_freq },
    { label: 'Hospitalized', value: yesNo(profile.hospital_before) },
    { label: 'Diabetes', value: yesNo(profile.diabetes) },
    { label: 'Hypertension', value: yesNo(profile.hypertension) },
  ];
  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-4">
      {items.map((it) => (
        <div key={it.label}>
          <p className="text-xs uppercase tracking-wide text-gray-500">{it.label}</p>
          <p className="text-base font-semibold text-white">{it.value}</p>
        </div>
      ))}
    </div>
  );
};

const OrganismCard: React.FC<{ organism: string; data: PredictionResult }> = ({
  organism,
  data,
}) => {
  const resistant = data.prediction === 'Resistant';
  const entries = Object.entries(data.antibiotic_predictions);
  const features = Object.entries(data.top_features).sort(
    (a, b) => Math.abs(b[1]) - Math.abs(a[1])
  );
  const maxFeature = features.length ? Math.max(...features.map(([, v]) => Math.abs(v))) : 1;
  const sources = data.sources ?? [];

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {resistant ? (
            <ShieldAlert className="text-red-400" size={22} />
          ) : (
            <ShieldCheck className="text-primary-400" size={22} />
          )}
          <h3 className="text-lg font-semibold italic text-white">{speciesLabel(organism)}</h3>
        </div>
        <div className="flex items-center gap-3">
          <span
            className={clsx(
              'px-3 py-1 rounded-full text-sm font-semibold ring-1 ring-inset',
              resistant
                ? 'bg-red-500/15 text-red-300 ring-red-500/30'
                : 'bg-primary-500/15 text-primary-300 ring-primary-500/30'
            )}
          >
            {data.prediction}
          </span>
          <span className="text-sm text-gray-400">
            {formatPercent(data.confidence)} confidence
          </span>
        </div>
      </CardHeader>

      <CardBody className="space-y-6">
        {data.suggestions.length > 0 && (
          <div>
            <div className="flex items-center gap-2 mb-2">
              <Sparkles className="text-primary-400" size={16} />
              <h4 className="font-semibold text-white">Suggested antibiotics</h4>
            </div>
            <div className="flex flex-wrap gap-2">
              {data.suggestions.map((s) => (
                <span
                  key={s}
                  className="px-3 py-1 rounded-full bg-primary-500/15 text-primary-200 text-sm font-medium border border-primary-500/30 shadow-glow-sm"
                >
                  {s}
                </span>
              ))}
            </div>
          </div>
        )}

        <div>
          <h4 className="font-semibold text-white mb-3">Antibiotic susceptibility panel</h4>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {entries.map(([code, label]) => {
              const isResistant = label === 'Resistant';
              const conf = data.antibiotic_confidences[code];
              return (
                <div
                  key={code}
                  className="flex items-center justify-between gap-3 rounded-lg border border-night-700 bg-night-850 px-3 py-2"
                >
                  <span className="text-sm text-gray-300">{antibioticLabel(code)}</span>
                  <div className="flex items-center gap-2 shrink-0">
                    {conf !== undefined && (
                      <span className="text-xs text-gray-500">{formatPercent(conf)}</span>
                    )}
                    <span
                      className={clsx(
                        'px-2 py-0.5 rounded text-xs font-bold',
                        isResistant ? 'bg-red-500/15 text-red-300' : 'bg-primary-500/15 text-primary-300'
                      )}
                    >
                      {isResistant ? 'R' : 'S'}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {features.length > 0 && (
          <div>
            <div className="flex items-center gap-2 mb-3">
              <BarChart3 className="text-primary-400" size={16} />
              <h4 className="font-semibold text-white">Top contributing factors (SHAP)</h4>
            </div>
            <div className="space-y-2">
              {features.slice(0, 8).map(([name, value]) => (
                <div key={name} className="flex items-center gap-3">
                  <span className="w-40 shrink-0 text-sm text-gray-400 truncate">
                    {name.replace(/^num__|^cat__/, '')}
                  </span>
                  <div className="flex-1 h-2 bg-night-700 rounded-full overflow-hidden">
                    <div
                      className={clsx(
                        'h-full rounded-full',
                        value >= 0 ? 'bg-primary-500 shadow-glow-sm' : 'bg-night-500'
                      )}
                      style={{ width: `${(Math.abs(value) / maxFeature) * 100}%` }}
                    />
                  </div>
                  <span className="w-14 text-right text-xs font-medium text-gray-400">
                    {value.toFixed(3)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {data.explanation && (
          <div className="rounded-xl bg-primary-500/[0.07] border border-primary-500/20 p-4">
            <h4 className="font-semibold text-primary-300 mb-1">Clinical explanation</h4>
            <p className="text-sm text-gray-300 leading-relaxed whitespace-pre-wrap">
              {data.explanation}
            </p>
            {sources.length > 0 && (
              <div className="mt-3 pt-3 border-t border-primary-500/20">
                <div className="flex items-center gap-2 mb-1.5">
                  <BookOpen className="text-primary-400" size={14} />
                  <h5 className="text-xs font-semibold uppercase tracking-wide text-primary-300">
                    Evidence sources
                  </h5>
                </div>
                <ul className="list-disc list-inside space-y-1 text-xs text-gray-400">
                  {sources.map((src) => (
                    <li key={src}>{src}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
};

export const ResultsPage: React.FC = () => {
  const navigate = useNavigate();
  const { result, profile, setResult } = usePredictionStore();
  const [restoring, setRestoring] = useState(!result);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  // Restore the most recent saved prediction after a page reload or when the
  // in-memory store is empty (e.g. a new browser tab).
  useEffect(() => {
    if (result) return;
    let cancelled = false;
    predictionApi
      .getLatest()
      .then((latest) => {
        if (cancelled) return;
        setResult(latest.profile ?? null, Object.keys(latest.results), {
          results: latest.results,
          batch_id: latest.batch_id ?? null,
        });
      })
      .catch((err) => {
        if (cancelled) return;
        // 404 simply means the user has no saved predictions yet.
        if (getApiErrorStatus(err) !== 404) {
          setRestoreError(handleApiError(err));
        }
      })
      .finally(() => {
        if (!cancelled) setRestoring(false);
      });
    return () => {
      cancelled = true;
    };
  }, [result, setResult]);

  if (restoring && !result) {
    return (
      <Layout>
        <Loading message="Loading your latest prediction…" />
      </Layout>
    );
  }

  if (!result) {
    return (
      <Layout>
        <div className="max-w-xl mx-auto text-center py-20">
          <h1 className="text-2xl font-bold text-white mb-3">No results yet</h1>
          {restoreError ? (
            <Alert type="error" message={restoreError} className="mb-6 text-left" />
          ) : (
            <p className="text-gray-400 mb-6">Run an analysis to see resistance predictions.</p>
          )}
          <Button onClick={() => navigate('/predict')}>Start a new analysis</Button>
        </div>
      </Layout>
    );
  }

  const organisms = Object.entries(result.results);

  const handleDiscuss = () => {
    const chat = useChatStore.getState();
    if (chat.sessionId === null) {
      chat.setPendingStartBatchId(predictionBatchKey(result));
    }
    navigate('/chat');
  };

  return (
    <Layout>
      <div className="max-w-4xl mx-auto">
        <div className="flex flex-wrap items-start justify-between gap-4 mb-6">
          <div>
            <h1 className="text-3xl font-bold text-white">Prediction Results</h1>
            <p className="text-gray-400 mt-2">
              {organisms.length} {organisms.length === 1 ? 'organism' : 'organisms'} analyzed against
              the full antibiotic panel.
            </p>
          </div>
          <div className="flex gap-3">
            <Button onClick={handleDiscuss}>
              <MessageSquare size={18} />
              Discuss with AI Co-pilot
            </Button>
            <Button variant="secondary" onClick={() => navigate('/predict')}>
              <RotateCcw size={18} />
              New
            </Button>
          </div>
        </div>

        {profile && (
          <Card className="mb-6">
            <CardHeader className="bg-primary-500/[0.07]">
              <h2 className="text-lg font-semibold text-primary-300">Patient Summary</h2>
            </CardHeader>
            <CardBody>
              <PatientSummary profile={profile} />
            </CardBody>
          </Card>
        )}

        <div className="space-y-6">
          {organisms.map(([organism, data]) => (
            <OrganismCard key={organism} organism={organism} data={data} />
          ))}
        </div>

        <p className="text-xs text-gray-400 text-center mt-8">{CLINICAL_DISCLAIMER}</p>
      </div>
    </Layout>
  );
};
