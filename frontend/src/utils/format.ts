export const formatDate = (date: string | Date): string => {
  const d = new Date(date);
  return d.toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
};

export const formatPercent = (value: number): string => {
  return `${(value * 100).toFixed(1)}%`;
};

// Resistance labels from the backend are binary: "Resistant" | "Susceptible".
export const resistanceBadgeColor = (label: string): string =>
  label === 'Resistant' ? 'bg-red-100 text-red-800' : 'bg-green-100 text-green-800';

export const clsx = (...classes: (string | undefined | null | false)[]): string => {
  return classes.filter(Boolean).join(' ');
};
