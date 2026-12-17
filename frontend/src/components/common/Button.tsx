import React from 'react';
import { clsx } from '../../utils/format';

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'danger' | 'ghost';
  size?: 'sm' | 'md' | 'lg';
  loading?: boolean;
  fullWidth?: boolean;
}

export const Button: React.FC<ButtonProps> = ({
  variant = 'primary',
  size = 'md',
  loading = false,
  fullWidth = false,
  disabled = false,
  className = '',
  children,
  ...rest
}) => {
  const baseClasses =
    'font-semibold rounded-xl transition-all duration-200 inline-flex items-center justify-center gap-2 active:scale-[0.98] focus:outline-none focus-visible:ring-2 focus-visible:ring-primary-400 focus-visible:ring-offset-2 focus-visible:ring-offset-night-950 disabled:cursor-not-allowed disabled:active:scale-100';

  const variantClasses = {
    primary:
      'bg-primary-500 text-night-950 shadow-glow-sm hover:bg-primary-400 hover:shadow-glow disabled:bg-night-600 disabled:text-gray-500 disabled:shadow-none',
    secondary:
      'bg-night-800 text-gray-200 ring-1 ring-inset ring-night-600 hover:bg-night-700 hover:ring-primary-500/40 disabled:text-gray-500',
    danger:
      'bg-red-600 text-white shadow-soft hover:bg-red-500 disabled:bg-night-600 disabled:text-gray-500 disabled:shadow-none',
    ghost: 'bg-transparent text-primary-300 hover:bg-primary-500/10 disabled:text-gray-600',
  };

  const sizeClasses = {
    sm: 'px-3.5 py-1.5 text-sm',
    md: 'px-5 py-2.5 text-sm',
    lg: 'px-6 py-3 text-base',
  };

  return (
    <button
      {...rest}
      disabled={disabled || loading}
      className={clsx(
        baseClasses,
        variantClasses[variant],
        sizeClasses[size],
        fullWidth && 'w-full',
        className
      )}
    >
      {loading && (
        <div className="w-4 h-4 border-2 border-current border-t-transparent rounded-full animate-spin" />
      )}
      {children}
    </button>
  );
};
