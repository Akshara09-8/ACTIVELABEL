// The project the user is working in (first visible one, remembered per browser).
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "./api";
import { useAuth } from "./auth";

const KEY = "activelabel.project";
const ProjectContext = createContext(null);

function remembered() {
  try {
    return Number(localStorage.getItem(KEY)) || null;
  } catch {
    return null;
  }
}

export function ProjectProvider({ children }) {
  const { token } = useAuth();
  const [projects, setProjects] = useState(null);
  const [projectId, setProjectId] = useState(remembered);
  const [error, setError] = useState(null);

  const reload = useCallback(async () => {
    try {
      const list = await api(token, "/projects");
      setProjects(list);
      setError(null);
      return list;
    } catch (e) {
      setError(e.message);
      setProjects([]);
      return [];
    }
  }, [token]);

  useEffect(() => {
    if (token) reload();
  }, [token, reload]);

  const choose = useCallback((id) => {
    setProjectId(id);
    try {
      localStorage.setItem(KEY, String(id));
    } catch {
      /* ignore */
    }
  }, []);

  const project = projects?.find((p) => p.id === projectId) ?? projects?.[0] ?? null;
  return (
    <ProjectContext.Provider value={{ projects, project, choose, reload, error }}>
      {children}
    </ProjectContext.Provider>
  );
}

export const useProject = () => useContext(ProjectContext);
