import React from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { Button } from './common/Button';
import { clsx } from '../utils/format';
import { Activity, LogOut, Menu, X, FlaskConical, BarChart3, MessageSquare } from 'lucide-react';

const NAV_LINKS = [
  { to: '/predict', label: 'Predict', icon: FlaskConical },
  { to: '/results', label: 'Results', icon: BarChart3 },
  { to: '/chat', label: 'Co-pilot', icon: MessageSquare },
];

const Brand: React.FC = () => (
  <Link to="/" className="flex items-center gap-2.5 group">
    <div className="w-9 h-9 rounded-xl bg-brand-gradient flex items-center justify-center text-night-950 shadow-glow-sm group-hover:scale-105 transition-transform">
      <Activity size={20} strokeWidth={2.5} />
    </div>
    <span className="font-bold text-lg tracking-tight text-white">
      Smart<span className="gradient-text">AMR</span>
    </span>
  </Link>
);

export const Navbar: React.FC = () => {
  const { isAuthenticated, logout, user } = useAuth();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = React.useState(false);

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  const linkClass = ({ isActive }: { isActive: boolean }) =>
    clsx(
      'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors',
      isActive
        ? 'bg-primary-500/10 text-primary-300 ring-1 ring-inset ring-primary-500/30'
        : 'text-gray-400 hover:text-primary-300 hover:bg-night-800'
    );

  return (
    <nav className="sticky top-0 z-50 glass border-b border-night-700/80">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex justify-between items-center h-16">
          <Brand />

          <div className="hidden md:flex items-center gap-1">
            {isAuthenticated ? (
              <>
                {NAV_LINKS.map(({ to, label, icon: Icon }) => (
                  <NavLink key={to} to={to} className={linkClass}>
                    <Icon size={16} />
                    {label}
                  </NavLink>
                ))}
                <div className="mx-2 h-6 w-px bg-night-700" />
                {user && (
                  <span className="flex items-center gap-2 pl-1 pr-2 text-sm text-gray-400">
                    <span className="w-7 h-7 rounded-full bg-primary-500/15 text-primary-300 ring-1 ring-inset ring-primary-500/30 flex items-center justify-center text-xs font-bold uppercase">
                      {user.username.slice(0, 2)}
                    </span>
                    <span className="hidden lg:inline font-medium text-gray-300">{user.username}</span>
                  </span>
                )}
                <Button variant="ghost" size="sm" onClick={handleLogout}>
                  <LogOut size={16} />
                  Logout
                </Button>
              </>
            ) : (
              <>
                <Link to="/login">
                  <Button variant="ghost" size="sm">
                    Sign in
                  </Button>
                </Link>
                <Link to="/signup">
                  <Button size="sm">Get started</Button>
                </Link>
              </>
            )}
          </div>

          <button
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            className="md:hidden p-2 rounded-lg text-gray-300 hover:bg-night-800"
            aria-label="Toggle menu"
          >
            {mobileMenuOpen ? <X size={22} /> : <Menu size={22} />}
          </button>
        </div>

        {mobileMenuOpen && (
          <div className="md:hidden pb-4 pt-2 space-y-1 animate-fade-in-fast">
            {isAuthenticated ? (
              <>
                {NAV_LINKS.map(({ to, label, icon: Icon }) => (
                  <NavLink
                    key={to}
                    to={to}
                    className={linkClass}
                    onClick={() => setMobileMenuOpen(false)}
                  >
                    <Icon size={16} />
                    {label}
                  </NavLink>
                ))}
                <Button
                  variant="ghost"
                  fullWidth
                  onClick={() => {
                    handleLogout();
                    setMobileMenuOpen(false);
                  }}
                  className="justify-start"
                >
                  <LogOut size={16} />
                  Logout
                </Button>
              </>
            ) : (
              <div className="flex flex-col gap-2 px-1">
                <Link to="/login" onClick={() => setMobileMenuOpen(false)}>
                  <Button variant="secondary" fullWidth size="sm">
                    Sign in
                  </Button>
                </Link>
                <Link to="/signup" onClick={() => setMobileMenuOpen(false)}>
                  <Button fullWidth size="sm">
                    Get started
                  </Button>
                </Link>
              </div>
            )}
          </div>
        )}
      </div>
    </nav>
  );
};
