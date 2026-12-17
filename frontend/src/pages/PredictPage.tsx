import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Check, FlaskConical } from 'lucide-react';
import { Layout } from '../components/Layout';
import { Button } from '../components/common/Button';
import { Input } from '../components/common/Input';
import { Select } from '../components/common/Select';
import { Card, CardBody, CardHeader } from '../components/common/Card';
import { Alert } from '../components/common/Alert';
import { usePrediction } from '../hooks/usePrediction';
import { clsx } from '../utils/format';
import {
  BACTERIAL_SPECIES,
  GENDER_OPTIONS,
  YES_NO_OPTIONS,
  MONTH_OPTIONS,
  CLINICAL_DISCLAIMER,
  speciesLabel,
} from '../constants';
import type { PatientProfile } from '../types';

const DEFAULT_PROFILE: PatientProfile = {
  age: 45,
  gender: 1,
  month: new Date().getMonth() + 1,
  infection_freq: 0,
  diabetes: 0,
  hypertension: 0,
  hospital_before: 0,
};

const validateProfile = (profile: PatientProfile): string | null => {
  if (!Number.isInteger(profile.age) || profile.age < 0 || profile.age > 120) {
    return 'Age must be a whole number between 0 and 120.';
  }
  if (!Number.isInteger(profile.infection_freq) || profile.infection_freq < 0 || profile.infection_freq > 50) {
    return 'Prior infections must be a whole number between 0 and 50.';
  }
  if (!Number.isInteger(profile.month) || profile.month < 1 || profile.month > 12) {
    return 'Month must be between 1 and 12.';
  }
  if (profile.gender !== 0 && profile.gender !== 1) {
    return 'Select a valid gender option.';
  }
  return null;
};

export const PredictPage: React.FC = () => {
  const navigate = useNavigate();
  const { isLoading, error, predict } = usePrediction();

  const [profile, setProfile] = useState<PatientProfile>(DEFAULT_PROFILE);
  const [selected, setSelected] = useState<string[]>([BACTERIAL_SPECIES[0]]);
  const [formError, setFormError] = useState<string | null>(null);

  const num = <K extends keyof PatientProfile>(key: K, value: string) =>
    setProfile((p) => ({
      ...p,
      [key]: (value === '' ? NaN : Number(value)) as PatientProfile[K],
    }));

  const toggleOrganism = (name: string) =>
    setSelected((prev) =>
      prev.includes(name) ? prev.filter((s) => s !== name) : [...prev, name]
    );

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setFormError(null);

    if (selected.length === 0) {
      setFormError('Select at least one bacterial species to analyze.');
      return;
    }
    const profileError = validateProfile(profile);
    if (profileError) {
      setFormError(profileError);
      return;
    }

    const result = await predict(profile, selected);
    if (result) {
      // usePrediction has already reset the chat state and queued a one-time
      // auto-start for this batch on the Chat page.
      navigate('/results');
    }
  };

  return (
    <Layout>
      <div className="max-w-3xl mx-auto">
        <div className="mb-8">
          <h1 className="text-3xl font-bold text-white">New AMR Analysis</h1>
          <p className="text-gray-400 mt-2">
            Enter the patient profile and select the bacterial species cultured. The model
            returns per-antibiotic resistance predictions with explainable AI.
          </p>
        </div>

        {(error || formError) && (
          <Alert type="error" message={error || formError!} className="mb-6" />
        )}

        <form onSubmit={handleSubmit} noValidate className="space-y-6">
          <Card>
            <CardHeader className="bg-primary-500/[0.07]">
              <h2 className="text-lg font-semibold text-primary-300">Patient Profile</h2>
            </CardHeader>
            <CardBody className="space-y-5">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <Input
                  type="number"
                  label="Age"
                  min={0}
                  max={120}
                  value={Number.isNaN(profile.age) ? '' : profile.age}
                  onChange={(e) => num('age', e.target.value)}
                  required
                />
                <Select
                  label="Gender"
                  options={GENDER_OPTIONS}
                  value={profile.gender}
                  onChange={(e) => num('gender', e.target.value)}
                />
                <Select
                  label="Month of Sample"
                  options={MONTH_OPTIONS}
                  value={profile.month}
                  onChange={(e) => num('month', e.target.value)}
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Input
                  type="number"
                  label="Prior Infections (last 12 months)"
                  min={0}
                  max={50}
                  value={Number.isNaN(profile.infection_freq) ? '' : profile.infection_freq}
                  onChange={(e) => num('infection_freq', e.target.value)}
                  helperText="Number of previous documented infections (0–50)"
                />
                <Select
                  label="Hospitalized in the past year"
                  options={YES_NO_OPTIONS}
                  value={profile.hospital_before}
                  onChange={(e) => num('hospital_before', e.target.value)}
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Select
                  label="Diabetes"
                  options={YES_NO_OPTIONS}
                  value={profile.diabetes}
                  onChange={(e) => num('diabetes', e.target.value)}
                />
                <Select
                  label="Hypertension"
                  options={YES_NO_OPTIONS}
                  value={profile.hypertension}
                  onChange={(e) => num('hypertension', e.target.value)}
                />
              </div>
            </CardBody>
          </Card>

          <Card>
            <CardHeader className="bg-primary-500/[0.07] flex items-center justify-between">
              <h2 className="text-lg font-semibold text-primary-300">Bacterial Species</h2>
              <span className="text-sm text-gray-400">{selected.length} selected</span>
            </CardHeader>
            <CardBody>
              <p className="text-sm text-gray-400 mb-4">
                Select one or more cultured organisms. Each is analyzed against the full
                antibiotic panel.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {BACTERIAL_SPECIES.map((name) => {
                  const active = selected.includes(name);
                  return (
                    <button
                      key={name}
                      type="button"
                      onClick={() => toggleOrganism(name)}
                      className={clsx(
                        'flex items-center gap-3 rounded-lg border px-4 py-3 text-left transition-colors',
                        active
                          ? 'border-primary-500/60 bg-primary-500/10 text-primary-200 shadow-glow-sm'
                          : 'border-night-700 text-gray-300 hover:border-primary-500/40 hover:bg-night-800'
                      )}
                    >
                      <span
                        className={clsx(
                          'flex h-5 w-5 items-center justify-center rounded border',
                          active
                            ? 'border-primary-500 bg-primary-500 text-night-950'
                            : 'border-night-600'
                        )}
                      >
                        {active && <Check size={14} strokeWidth={3} />}
                      </span>
                      <span className="text-sm font-medium italic">{speciesLabel(name)}</span>
                    </button>
                  );
                })}
              </div>
            </CardBody>
          </Card>

          <div className="flex flex-col gap-4">
            <Button type="submit" size="lg" fullWidth loading={isLoading}>
              <FlaskConical size={18} />
              {isLoading ? 'Analyzing…' : 'Run AMR Prediction'}
            </Button>
            <p className="text-xs text-gray-400 text-center">{CLINICAL_DISCLAIMER}</p>
          </div>
        </form>
      </div>
    </Layout>
  );
};
