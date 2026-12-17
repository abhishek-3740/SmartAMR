import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  ShieldCheck,
  Brain,
  MessagesSquare,
  Activity,
  Sparkles,
  FlaskConical,
  BarChart3,
  Stethoscope,
  CheckCircle2,
} from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { Button } from '../components/common/Button';
import { useAuth } from '../hooks/useAuth';
import { clsx } from '../utils/format';

const STATS = [
  { value: '15+', label: 'Antibiotics scored' },
  { value: '9', label: 'Bacterial species' },
  { value: 'SHAP', label: 'Explainable AI' },
  { value: 'RAG', label: 'Guideline-grounded' },
];

const FEATURES = [
  {
    icon: Brain,
    eyebrow: 'Prediction',
    title: 'Multi-label resistance prediction',
    desc: 'A single patient profile is scored against the full antibiotic panel in one pass — each drug labelled susceptible or resistant with a calibrated confidence.',
    points: ['Per-antibiotic verdicts', 'Confidence scoring', 'Batch multi-organism runs'],
  },
  {
    icon: ShieldCheck,
    eyebrow: 'Explainability',
    title: 'Transparent by design',
    desc: 'Every prediction ships with SHAP feature attributions, so clinicians can see exactly which risk factors drove the model — never a black box.',
    points: ['SHAP risk factors', 'Ranked contributions', 'Auditable outputs'],
  },
  {
    icon: MessagesSquare,
    eyebrow: 'AI Co-pilot',
    title: 'A co-pilot grounded in evidence',
    desc: 'Ask follow-up questions in plain language. The assistant is grounded in your results and retrieval-augmented from clinical guidelines.',
    points: ['Context-aware chat', 'Cited guidance', 'Saved sessions'],
  },
];

const STEPS = [
  { icon: FlaskConical, title: 'Enter the case', desc: 'Patient profile, comorbidities, and the cultured species.' },
  { icon: Activity, title: 'Model analysis', desc: 'Multi-label prediction across the full antibiotic panel.' },
  { icon: BarChart3, title: 'Review results', desc: 'Verdicts, confidence, SHAP factors, and suggestions.' },
  { icon: Stethoscope, title: 'Ask the co-pilot', desc: 'Interrogate the findings with a grounded AI assistant.' },
];

// Small decorative "product" mock of a result card.
const ResultMock: React.FC = () => {
  const rows = [
    { name: 'Ciprofloxacin', r: false },
    { name: 'Imipenem', r: false },
    { name: 'Amoxicillin / Amp.', r: true },
    { name: 'Gentamicin', r: false },
    { name: 'Cefotaxime', r: true },
  ];
  return (
    <div className="surface p-5 w-full max-w-sm text-left shadow-glow">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <ShieldCheck className="text-primary-400" size={18} />
          <span className="font-semibold italic text-gray-100 text-sm">Escherichia coli</span>
        </div>
        <span className="px-2.5 py-0.5 rounded-full bg-primary-500/15 text-primary-300 text-xs font-semibold ring-1 ring-inset ring-primary-500/30">
          92% conf.
        </span>
      </div>
      <div className="space-y-2">
        {rows.map((row) => (
          <div key={row.name} className="flex items-center justify-between text-sm">
            <span className="text-gray-400">{row.name}</span>
            <span
              className={clsx(
                'px-2 py-0.5 rounded text-xs font-bold',
                row.r ? 'bg-red-500/15 text-red-300' : 'bg-primary-500/15 text-primary-300'
              )}
            >
              {row.r ? 'R' : 'S'}
            </span>
          </div>
        ))}
      </div>
      <div className="mt-4 pt-4 border-t border-night-700">
        <p className="text-xs text-gray-500 mb-1.5">Top risk factor</p>
        <div className="flex items-center gap-2">
          <div className="flex-1 h-1.5 rounded-full bg-night-700 overflow-hidden">
            <div className="h-full w-3/4 bg-primary-500 rounded-full shadow-glow-sm" />
          </div>
          <span className="text-xs font-medium text-gray-400">Prior hospitalization</span>
        </div>
      </div>
    </div>
  );
};

export const HomePage: React.FC = () => {
  const navigate = useNavigate();
  const { isAuthenticated } = useAuth();

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />

      {/* Hero */}
      <section className="relative overflow-hidden bg-dots">
        <div className="absolute inset-0 bg-gradient-to-b from-primary-500/10 via-night-950 to-night-950" />
        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-20 pb-16 text-center">
          <span className="eyebrow animate-fade-in">
            <Sparkles size={14} />
            Explainable AMR intelligence
          </span>
          <h1 className="mt-6 text-4xl sm:text-6xl font-extrabold tracking-tight text-white animate-fade-in">
            The clinical co-pilot for
            <br className="hidden sm:block" />
            <span className="gradient-text"> antibiotic resistance</span>
          </h1>
          <p className="mt-6 max-w-2xl mx-auto text-lg text-gray-400 animate-fade-in">
            SmartAMR predicts antimicrobial resistance across the full antibiotic panel, explains
            every prediction with SHAP, and lets clinicians interrogate the results with a
            guideline-grounded AI assistant.
          </p>
          <div className="mt-8 flex flex-col sm:flex-row items-center justify-center gap-3 animate-fade-in">
            <Button size="lg" onClick={() => navigate(isAuthenticated ? '/predict' : '/signup')}>
              {isAuthenticated ? 'Start an analysis' : 'Get started — free'}
              <ArrowRight size={18} />
            </Button>
            {!isAuthenticated && (
              <Button size="lg" variant="secondary" onClick={() => navigate('/login')}>
                Sign in
              </Button>
            )}
          </div>

          {/* Product mock */}
          <div className="mt-16 flex justify-center animate-fade-in">
            <div className="relative">
              <div className="absolute -inset-6 bg-brand-gradient opacity-25 blur-3xl rounded-full" />
              <div className="relative animate-float">
                <ResultMock />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Stats */}
      <section className="border-y border-night-700 bg-night-900/40">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-10 grid grid-cols-2 md:grid-cols-4 gap-6">
          {STATS.map((s) => (
            <div key={s.label} className="text-center">
              <p className="text-3xl font-extrabold gradient-text">{s.value}</p>
              <p className="mt-1 text-sm text-gray-400">{s.label}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Features */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20 space-y-20">
        {FEATURES.map((f, idx) => {
          const Icon = f.icon;
          const reversed = idx % 2 === 1;
          return (
            <div
              key={f.title}
              className={clsx(
                'grid lg:grid-cols-2 gap-10 items-center',
                reversed && 'lg:[&>*:first-child]:order-2'
              )}
            >
              <div>
                <span className="eyebrow">{f.eyebrow}</span>
                <h2 className="mt-4 text-3xl font-bold text-white">{f.title}</h2>
                <p className="mt-4 text-gray-400 leading-relaxed">{f.desc}</p>
                <ul className="mt-6 flex flex-wrap gap-2">
                  {f.points.map((p) => (
                    <li
                      key={p}
                      className="inline-flex items-center gap-1.5 rounded-full bg-night-800 border border-night-600 px-3 py-1.5 text-sm font-medium text-gray-300"
                    >
                      <CheckCircle2 size={15} className="text-primary-400" />
                      {p}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="flex justify-center">
                <div className="surface surface-hover p-8 w-full max-w-md">
                  <div className="w-14 h-14 rounded-2xl bg-brand-gradient flex items-center justify-center text-night-950 shadow-glow mb-5">
                    <Icon size={26} />
                  </div>
                  <h3 className="text-lg font-semibold text-white">{f.title}</h3>
                  <p className="mt-2 text-sm text-gray-400">{f.desc}</p>
                </div>
              </div>
            </div>
          );
        })}
      </section>

      {/* How it works */}
      <section className="bg-night-900/40 border-t border-night-700">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20">
          <div className="text-center max-w-2xl mx-auto">
            <span className="eyebrow">Workflow</span>
            <h2 className="mt-4 text-3xl font-bold text-white">From culture to clinical decision</h2>
            <p className="mt-3 text-gray-400">Four steps from a patient case to an explained recommendation.</p>
          </div>
          <div className="mt-12 grid sm:grid-cols-2 lg:grid-cols-4 gap-6">
            {STEPS.map((step, i) => {
              const Icon = step.icon;
              return (
                <div key={step.title} className="surface surface-hover p-6 relative">
                  <span className="absolute top-5 right-5 text-5xl font-extrabold text-night-700 select-none">
                    {i + 1}
                  </span>
                  <div className="w-11 h-11 rounded-xl bg-primary-500/10 text-primary-300 ring-1 ring-inset ring-primary-500/30 flex items-center justify-center mb-4">
                    <Icon size={22} />
                  </div>
                  <h3 className="font-semibold text-white">{step.title}</h3>
                  <p className="mt-2 text-sm text-gray-400">{step.desc}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* CTA band */}
      <section className="max-w-7xl mx-auto w-full px-4 sm:px-6 lg:px-8 py-16">
        <div className="relative overflow-hidden rounded-3xl bg-brand-gradient px-8 py-14 text-center shadow-elevated">
          <div className="absolute inset-0 bg-dots opacity-20" />
          <div className="relative">
            <h2 className="text-3xl sm:text-4xl font-bold text-night-950">
              Make faster, evidence-based antibiotic decisions
            </h2>
            <p className="mt-4 text-night-900/80 max-w-2xl mx-auto font-medium">
              Join SmartAMR and turn patient data into explainable resistance predictions in seconds.
            </p>
            <div className="mt-8 flex justify-center">
              <Button
                size="lg"
                onClick={() => navigate(isAuthenticated ? '/predict' : '/signup')}
                className="bg-night-950 !text-primary-300 hover:bg-night-900 hover:!shadow-elevated"
              >
                {isAuthenticated ? 'Start an analysis' : 'Create your free account'}
                <ArrowRight size={18} />
              </Button>
            </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-night-700 bg-night-950">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 flex flex-col sm:flex-row items-center justify-between gap-4">
          <Link to="/" className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-brand-gradient flex items-center justify-center text-night-950">
              <Activity size={17} />
            </div>
            <span className="font-bold text-white">
              Smart<span className="gradient-text">AMR</span>
            </span>
          </Link>
          <p className="text-xs text-gray-500 text-center sm:text-right max-w-md">
            © {new Date().getFullYear()} SmartAMR · Clinical decision support — not a substitute for
            professional medical judgment.
          </p>
        </div>
      </footer>
    </div>
  );
};
