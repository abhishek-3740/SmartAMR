import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Activity } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { Button } from '../components/common/Button';
import { Input } from '../components/common/Input';
import { Card, CardBody } from '../components/common/Card';
import { Alert } from '../components/common/Alert';

export const LoginPage: React.FC = () => {
  const { login, isLoading, error, setError } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ username: '', password: '' });

  // Clear any stale auth error left over from a previous page.
  useEffect(() => {
    setError(null);
  }, [setError]);

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!form.username || !form.password) return;
    const success = await login(form.username.trim(), form.password);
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
              <h1 className="text-2xl font-bold text-white">Welcome back</h1>
              <p className="text-gray-400 text-sm mt-1">
                Sign in to access the AMR clinical co-pilot.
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
                required
              />
              <Input
                type="password"
                label="Password"
                placeholder="••••••••"
                autoComplete="current-password"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                required
              />
              <Button type="submit" fullWidth loading={isLoading}>
                Sign In
              </Button>
            </form>

            <p className="text-center text-gray-400 text-sm">
              Don't have an account?{' '}
              <Link to="/signup" className="text-primary-600 hover:text-primary-700 font-semibold">
                Create one
              </Link>
            </p>
          </CardBody>
        </Card>
      </div>
    </div>
  );
};
