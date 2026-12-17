import React from 'react';
import { Layout } from '../components/Layout';

export const NotFoundPage: React.FC = () => {
  return (
    <Layout>
      <div className="max-w-md mx-auto text-center py-16">
        <h1 className="text-7xl font-extrabold gradient-text mb-4">404</h1>
        <h2 className="text-2xl font-semibold text-gray-200 mb-4">Page Not Found</h2>
        <p className="text-gray-400 mb-8">
          The page you're looking for doesn't exist or has been moved.
        </p>
        <a href="/" className="text-primary-600 hover:text-primary-700 font-semibold">
          Go back home
        </a>
      </div>
    </Layout>
  );
};
