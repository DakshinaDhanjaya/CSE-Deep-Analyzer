import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {AppearanceProvider} from './lib/appearance.js';
import App from './App.tsx';
import './styles/theme.css';
import './index.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AppearanceProvider>
      <App />
    </AppearanceProvider>
  </StrictMode>,
);
