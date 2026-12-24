import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import Layout from './components/Layout.tsx';
import { AppearanceProvider } from './lib/appearance.tsx';
import { AuthProvider } from './lib/auth.tsx';
import CompanyDetailPage from './pages/CompanyDetailPage.tsx';
import ComparePage from './pages/ComparePage.tsx';
import HomePage from './pages/HomePage.tsx';
import MethodologyPage from './pages/MethodologyPage.tsx';
import OptimizerPage from './pages/OptimizerPage.tsx';
import PortfolioPage from './pages/PortfolioPage.tsx';
import ScreenerPage from './pages/ScreenerPage.tsx';
import SectorsPage from './pages/SectorsPage.tsx';

export default function App() {
  return (
    <BrowserRouter>
      <AppearanceProvider>
        <AuthProvider>
          <Layout>
            <Routes>
              <Route path="/" element={<HomePage />} />
              <Route path="/recommendations" element={<ScreenerPage />} />
              <Route path="/company/:symbol" element={<CompanyDetailPage />} />
              <Route path="/sectors" element={<SectorsPage />} />
              <Route path="/compare" element={<ComparePage />} />
              <Route path="/optimizer" element={<OptimizerPage />} />
              <Route path="/portfolio" element={<PortfolioPage />} />
              <Route path="/methodology" element={<MethodologyPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Layout>
        </AuthProvider>
      </AppearanceProvider>
    </BrowserRouter>
  );
}
