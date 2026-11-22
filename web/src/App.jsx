import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import ServerStatus from "./components/ServerStatus";
import Shell from "./components/Shell";
import { Loading } from "./components/ui";
import Dashboard from "./pages/Dashboard";
import Labelling from "./pages/Labelling";
import Login from "./pages/Login";
import NotFound from "./pages/NotFound";
import Settings from "./pages/Settings";
import { ProjectProvider } from "./project";

function RequireSignIn({ children }) {
  const { token, ready } = useAuth();
  const loc = useLocation();
  if (!ready)
    return (
      <div className="mx-auto max-w-[1240px] px-8">
        <Loading what="Signing in" />
      </div>
    );
  if (!token) return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  return children;
}

export default function App() {
  const { token, me } = useAuth();
  const home = me?.role === "guest" ? "/dashboard" : "/label";
  return (
    <>
      <ServerStatus />
      <Routes>
        <Route path="/" element={<Navigate to={token ? home : "/login"} replace />} />
        <Route path="/login" element={token && me ? <Navigate to={home} replace /> : <Login />} />
        <Route
          element={
            <RequireSignIn>
              <ProjectProvider>
                <Shell />
              </ProjectProvider>
            </RequireSignIn>
          }
        >
          <Route path="/label" element={<Labelling />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  );
}
