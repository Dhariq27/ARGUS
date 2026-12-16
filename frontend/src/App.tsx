import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import AppLayout from './layouts/AppLayout';
import Dashboard from './pages/Dashboard';
import DataUpload from './pages/DataUpload';
import SiuQueue from './pages/SiuQueue';
import Workbench, { WorkbenchLanding } from './pages/Workbench';
import NetworkExplorer from './pages/NetworkExplorer';
import Analytics from './pages/Analytics';
import CustomRules from './pages/CustomRules';

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="data" element={<DataUpload />} />
          <Route path="queue" element={<SiuQueue />} />
          <Route path="workbench" element={<WorkbenchLanding />} />
          <Route path="cases/:caseId" element={<Workbench />} />
          <Route path="networks" element={<NetworkExplorer />} />
          <Route path="networks/:networkId" element={<NetworkExplorer />} />
          <Route path="analytics" element={<Analytics />} />
          <Route path="rules" element={<CustomRules />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
