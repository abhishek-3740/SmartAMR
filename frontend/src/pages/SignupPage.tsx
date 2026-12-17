import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Activity } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { Button } from '../components/common/Button';
import { Input } from '../components/common/Input';
import { Card, CardBody } from '../components/common/Card';
import { Alert } from '../components/common/Alert';

const MAX_PASSWORD_BYTES = 72;
const utf8Bytes = (value: string): number => new TextEncoder().encode(value).length;

export const SignupPage: React.FC = () => {
  const { signup, isLoading, error, setError } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ username: '', password: '', confirm: '' });
  const [fieldError, setFieldError] = useState<Record<string, string>>({});

  // Clear any stale auth error left over from a previous page.
  useEffect(() => {
    setError(null);
  }, [setError]);

  const validate = () => {
    const e: Record<string, string> = {};
    const username = form.username.trim();
    if (username.length < 3 || username.length > 100) {
      e.username = 'Username must be between 3 and 100 characters';
    }
    if (!form.password.trim()) {
      e.password = 'Password must not be empty';
    } else if (form.password.length < 6) {
      e.password = 'Password must be at least 6 characters';
    } else if (utf8Bytes(form.password) > MAX_PASSWORD_BYTES) {
      e.password = 'Password must be at most 72 UTF-8 bytes';
    }
    if (form.password !== form.confirm) e.confirm = 'Passwords do not match';
    setFieldError(e);
    return Object.keys(e).length === 0;
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!validate()) return;
    const success = await signup(form.username.trim(), form.password);
    if (success) navigate('/predict');
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-night-950 bg-dots px-4 py-10">
      <div className="w-full max-w-md relative">
        <div className="absolute -top-10 left-1/2 -translate-x-1/2 w-72 h-72 bg-brand-gradient opacity-10 blur-3xl rounded-full -z-10" />
        <Link to="/" className="flex items-center justify-center gap-2.5 mb-6">
          <div className="w-10 h-10 bg-brand-gradient rounded-xl flex items-center justify-center text-white shadow-glow">
            <Activity size={22} />
          </div>
          <span className="text-2xl font-bold text-white">
            Smart<span className="gradient-text">AMR</span>
          </span>
        </Link>

        <Card className="shadow-elevated">
          <CardBody className="space-y-6 p-8">
            <div>
              <h1 className="text-2xl font-bold text-white">Create your account</h1>
              <p className="text-gray-400 text-sm mt-1">
                Start generating AMR predictions in minutes.
              </p>
            </div>

            {error && <Alert type="error" message={error} />}

            <form onSubmit={handleSubmit} className="space-y-4">
              <Input
                label="Username"
                placeholder="dr.smith"
                autoComplete="username"
                value={form.username}
                onChange={(e) => setForm({ ...form, username: e.target.value })}
                error={fieldError.username}
                required
              />
              <Input
                type="password"
                label="Password"
                placeholder="••••••••"
                autoComplete="new-password"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                error={fieldError.password}
                required
              />
              <Input
                type="password"
                label="Confirm Password"
                placeholder="••••••••"
                autoComplete="new-password"
                value={form.confirm}
                onChange={(e) => setForm({ ...form, confirm: e.target.value })}
                error={fieldError.confirm}
                required
              />
              <Button type="submit" fullWidth loading={isLoading}>
                Create Account
              </Button>
            </form>

            <p className="text-center text-gray-400 text-sm">
              Already have an account?{' '}
              <Link to="/login" className="text-primary-600 hover:text-primary-700 font-semibold">
                Sign in
              </Link>
            </p>
          </CardBody>
        </Card>
      </div>
    </div>
  );
};
