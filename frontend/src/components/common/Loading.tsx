import React from 'react';

export const Loading: React.FC<{ message?: string }> = ({ message = 'Loading...' }) => {
  return (
    <div className="flex flex-col items-center justify-center py-12">
      <div className="w-12 h-12 border-4 border-night-700 border-t-primary-400 rounded-full animate-spin mb-4 shadow-glow-sm" />
      <p className="text-gray-400">{message}</p>
    </div>
  );
};
