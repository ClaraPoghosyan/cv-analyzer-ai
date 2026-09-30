// Production build: the app is served behind a reverse proxy (see nginx.conf) that forwards /api to the backend.
export const environment = {
  production: true,
  apiUrl: '/api',
};
