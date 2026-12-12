import {Navigate, Route, Routes, useLocation} from "react-router-dom";
import {useCallback, useEffect, useState} from "react";
import {api} from "./api/client.js";
import LoginPage from "./pages/LoginPage.jsx";
import LandingPage from "./pages/LandingPage.jsx";
import ProjectsView from "./views/ProjectsView.jsx";
import ProjectWorkspace from "./views/ProjectWorkspace.jsx";
import PaperAuditPage from "./pages/PaperAuditPage.jsx";
import AiPromptSettingsPage from "./pages/AiPromptSettingsPage.jsx";
import GrokbotApiSettingsPage from "./pages/GrokbotApiSettingsPage.jsx";
import EvalsDashboardPage from "./pages/EvalsDashboardPage.jsx";
import DocumentationPage from "./pages/DocumentationPage.jsx";

export default function App() {
  const [username, setUsername] = useState("");
  const location = useLocation();

  useEffect(() => {
    if (location.pathname === "/" || location.pathname === "/login") {
      setUsername("");
      return;
    }
    api("/api/me")
      .then((me) => setUsername(me.username))
      .catch(() => setUsername(""));
  }, [location.pathname]);

  const logout = useCallback(async () => {
    await fetch("/api/logout", {method: "POST", credentials: "include"});
    window.location.href = "/login";
  }, []);

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<LandingPage />} />
      <Route path="/documentations" element={<DocumentationPage username={username} />} />
      <Route path="/projects" element={<ProjectsView username={username} onLogout={logout} />} />
      <Route path="/evals" element={<EvalsDashboardPage username={username} onLogout={logout} />} />
      <Route path="/settings/ai-prompts" element={<AiPromptSettingsPage username={username} onLogout={logout} />} />
      <Route
        path="/settings/grokbot-api"
        element={<GrokbotApiSettingsPage username={username} onLogout={logout} />}
      />
      <Route
        path="/projects/:projectId/papers/:paperId/audit"
        element={<PaperAuditPage username={username} onLogout={logout} />}
      />
      <Route
        path="/projects/:projectId/:stage?"
        element={<ProjectWorkspace username={username} onLogout={logout} />}
      />
      <Route path="*" element={<Navigate to="/projects" replace />} />
    </Routes>
  );
}
