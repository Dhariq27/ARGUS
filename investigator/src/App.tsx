import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './auth/AuthContext';
import Shell from './components/Shell';
import { UpdateBanner } from './components/InstallApp';
import Login from './pages/Login';
import Register from './pages/Register';
import MyCases from './pages/MyCases';
import CaseWorkspace from './pages/CaseWorkspace';

function Routed() {
  const { investigator } = useAuth();
  if (!investigator) {
    return (
      <>
        <div className="safe-top fixed inset-x-0 top-0 z-50"><UpdateBanner /></div>
        <Routes>
          <Route path="register" element={<Register />} />
          <Route path="*" element={<Login />} />
        </Routes>
      </>
    );
  }
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<MyCases />} />
        <Route path="cases/:caseId" element={<CaseWorkspace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AuthProvider>
        <Routed />
      </AuthProvider>
    </BrowserRouter>
  );
}
