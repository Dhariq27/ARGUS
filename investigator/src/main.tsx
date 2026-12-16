import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import { initPwa } from './pwa/pwa';
import './index.css';

// Install prompt capture + service worker (production builds only); see src/pwa/pwa.ts
initPwa();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
