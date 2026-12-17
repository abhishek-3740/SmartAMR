import React from 'react';
import { Activity } from 'lucide-react';
import { Navbar } from './Navbar';

interface LayoutProps {
  children: React.ReactNode;
}

export const Layout: React.FC<LayoutProps> = ({ children }) => {
  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />
      <main className="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 animate-fade-in">
        {children}
      </main>
      <footer className="border-t border-night-700 bg-night-950/60">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 flex flex-col sm:flex-row items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-sm text-gray-400">
            <Activity size={16} className="text-primary-400" />
            <span className="font-semibold text-gray-200">SmartAMR</span>
            <span className="text-night-600">·</span>
            <span>© {new Date().getFullYear()}</span>
          </div>
          <p className="text-xs text-gray-500 text-center sm:text-right max-w-md">
            Clinical decision support — not a substitute for professional medical judgment or
            laboratory confirmation.
          </p>
        </div>
      </footer>
    </div>
  );
};
