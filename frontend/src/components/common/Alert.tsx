import React from 'react';
import { AlertCircle, CheckCircle, InfoIcon, AlertTriangle } from 'lucide-react';
import { clsx } from '../../utils/format';

interface AlertProps {
  type: 'error' | 'success' | 'info' | 'warning';
  title?: string;
  message: string;
  onClose?: () => void;
  className?: string;
}

export const Alert: React.FC<AlertProps> = ({
  type,
  title,
  message,
  onClose,
  className = '',
}) => {
  const baseClasses = 'p-4 rounded-xl flex items-start gap-3';
  const typeClasses = {
    error: 'bg-red-500/10 border border-red-500/30',
    success: 'bg-primary-500/10 border border-primary-500/30',
    info: 'bg-sky-500/10 border border-sky-500/30',
    warning: 'bg-amber-500/10 border border-amber-500/30',
  };

  const iconClasses = {
    error: 'text-red-400',
    success: 'text-primary-400',
    info: 'text-sky-400',
    warning: 'text-amber-400',
  };

  const textClasses = {
    error: 'text-red-300',
    success: 'text-primary-200',
    info: 'text-sky-200',
    warning: 'text-amber-200',
  };

  const Icon = {
    error: AlertCircle,
    success: CheckCircle,
    info: InfoIcon,
    warning: AlertTriangle,
  }[type];

  return (
    <div className={clsx(baseClasses, typeClasses[type], className)}>
      <Icon className={clsx('flex-shrink-0 w-5 h-5 mt-0.5', iconClasses[type])} />
      <div className="flex-1">
        {title && <h3 className={clsx('font-semibold', textClasses[type])}>{title}</h3>}
        <p className={clsx(textClasses[type])}>{message}</p>
      </div>
      {onClose && (
        <button
          onClick={onClose}
          className="text-gray-500 hover:text-gray-300 flex-shrink-0"
        >
          ✕
        </button>
      )}
    </div>
  );
};
