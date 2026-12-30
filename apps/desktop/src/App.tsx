import { lazy, Suspense, useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Dashboard } from "./features/dashboard/Dashboard";
import { ProjectWorkspace } from "./features/projects/ProjectWorkspace";
import { useRenderWatcher } from "./features/production/useRenderWatcher";
import { backendLabel, Settings } from "./features/settings/Settings";
import { settingsApi } from "./features/settings/settingsApi";
import type { Project } from "./types/project";
import type { BackendStatus } from "./types/studio";
import "./App.css";
import "./features/content/content.css";
import "./features/production/production.css";

// Loaded when first opened, so the window appears sooner.
const ContentWorkspace = lazy(() => import("./features/content/ContentWorkspace").then(module => ({ default: module.ContentWorkspace })));
const AiStudio = lazy(() => import("./features/studio/AiStudio").then(module => ({ default: module.AiStudio })));
const GeoWorkspace = lazy(() => import("./features/geo/GeoWorkspace").then(module => ({ default: module.GeoWorkspace })));
const ProductionWorkspace = lazy(() => import("./features/production/ProductionWorkspace").then(module => ({ default: module.ProductionWorkspace })));
const MediaLibraryPage = lazy(() => import("./features/production/MediaLibrary").then(module => ({ default: module.MediaLibraryPage })));
const Templates = lazy(() => import("./features/templates/Templates").then(module => ({ default: module.Templates })));

type Page = "Dashboard" | "Projects" | "Content Studio" | "AI Studio" | "Geographic Workspace" | "Create Video" | "Media Library" | "Templates" | "Settings";
const navigation: { label: Page; icon: string }[] = [
  { label: "Dashboard", icon: "grid" }, { label: "Projects", icon: "folder" },
  { label: "Content Studio", icon: "text" }, { label: "AI Studio", icon: "spark" }, { label: "Geographic Workspace", icon: "globe" },
  { label: "Create Video", icon: "film" }, { label: "Media Library", icon: "image" },
  { label: "Templates", icon: "layers" }, { label: "Settings", icon: "settings" },
];
const THEME_KEY = "geochronicle-theme";
const savedTheme = () => { try { return localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark"; } catch { return "dark"; } };

function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const paths: Record<string, string> = { grid: "M3 3h7v7H3z M14 3h7v7h-7z M14 14h7v7h-7z M3 14h7v7H3z", folder: "M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z", spark: "m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z M19 14l1 2.5 2 1-2 1-1 2.5-1-2.5-2-1 2-1z", text: "M5 4h14v16H5z M8 8h8 M8 12h8 M8 16h5", film: "M4 5h16v14H4z M8 5v14 M16 5v14 M4 9.5h4 M4 14.5h4 M16 9.5h4 M16 14.5h4", globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M3 12h18 M12 3c5 5 5 13 0 18 M12 3c-5 5-5 13 0 18", image: "M4 4h16v16H4z M4 16l5-5 4 4 3-3 4 4 M15 9h.01", layers: "m12 3 9 5-9 5-9-5z M3 12l9 5 9-5 M3 16l9 5 9-5", settings: "M4 7h9 M17 7h3 M4 17h3 M11 17h9 M15 5a2 2 0 1 0 0 4 2 2 0 0 0 0-4z M9 15a2 2 0 1 0 0 4 2 2 0 0 0 0-4z" };
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name] ?? paths.grid} /></svg>;
}
function BrandMark() { return <div className="brand-mark" aria-hidden="true"><span /><span /><span /></div>; }

function App() {
  const [backend, setBackend] = useState<BackendStatus>({ state: "starting", database_ready: false, error: null });
  const [page, setPage] = useState<Page>("Dashboard");
  const [projectMode, setProjectMode] = useState<"list" | "create">("list");
  const [projectId, setProjectId] = useState<number | undefined>();
  const [theme, setTheme] = useState<"dark" | "light">(savedTheme);
  const [version, setVersion] = useState("");
  const [revision, setRevision] = useState(0);
  const renders = useRenderWatcher();
  const refreshBackend = () => invoke<BackendStatus>("backend_status").then(setBackend).catch(() => setBackend({ state: "error", database_ready: false, error: "Backend status unavailable" }));
  const retryBackend = () => { setBackend({ state: "starting", database_ready: false, error: null }); void invoke<BackendStatus>("retry_backend").then(setBackend).catch(error => setBackend({ state: "error", database_ready: false, error: typeof error === "string" ? error : "Backend could not start" })); };
  useEffect(() => { void refreshBackend(); const timer = window.setInterval(() => void refreshBackend(), 5000); return () => window.clearInterval(timer); }, []);
  useEffect(() => { settingsApi.info().then(info => setVersion(info?.version ?? "")).catch(() => { /* The version is only informative. */ }); }, []);
  useEffect(() => { try { localStorage.setItem(THEME_KEY, theme); } catch { /* The choice lasts until the app closes. */ } }, [theme]);
  // A workspace starts at its top, not where the last one was scrolled to.
  useEffect(() => { document.documentElement.scrollTop = 0; }, [page, projectId]);

  const openNewProject = () => { setPage("Projects"); setProjectMode("create"); setProjectId(undefined); };
  const openProjects = () => { setPage("Projects"); setProjectMode("list"); setProjectId(undefined); };
  const openProject = (project: Project) => { setPage("Projects"); setProjectMode("list"); setProjectId(project.id); };
  const openContentForProject = (project: Project) => { setProjectId(project.id); setPage("Content Studio"); };
  const openPageForProject = (next: Page) => (project: Project) => { setProjectId(project.id); setPage(next); };
  const backToProject = () => projectId ? openProject({ id: projectId } as Project) : openProjects();
  const goToPage = (next: Page) => { setPage(next); if (next === "Projects") { setProjectMode("list"); setProjectId(undefined); } };

  return <div className={`app-shell${theme === "light" ? " light-theme" : ""}`}>
    <aside className="sidebar">
      <button className="brand" onClick={() => goToPage("Dashboard")} aria-label="GeoChronicle home"><BrandMark /><span className="brand-copy"><strong>GeoChronicle</strong><small>STUDIO</small></span></button>
      <div className="workspace-label">WORKSPACE</div>
      <nav className="side-nav" aria-label="Main navigation">{navigation.map(item => <button key={item.label} className={`nav-item${page === item.label ? " active" : ""}`} onClick={() => goToPage(item.label)} aria-current={page === item.label ? "page" : undefined}><Icon name={item.icon} /><span>{item.label}</span></button>)}</nav>
      <div className="sidebar-bottom"><div className="storage-card"><div className="storage-icon"><Icon name="folder" /></div><div><strong>GeoChronicle</strong><span>Local workspace</span></div><span className={`online-dot${backend.state !== "ready" ? " offline" : ""}`} /></div><button className="profile" onClick={() => goToPage("Settings")}><div className="avatar">GC</div><span><strong>Creator workspace</strong><small>Local profile</small></span><Icon name="settings" /></button></div>
    </aside>
    <main className="main-area">
      <header className="topbar"><div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><strong>{page}</strong></div><div className="top-actions"><button className="status-pill" onClick={() => void refreshBackend()} title={backend.error || "Refresh backend status"}><i className={`status-${backend.state}`} /> Backend {backend.state === "ready" ? `connected · DB ${backend.database_ready ? "ready" : "unavailable"}` : backendLabel(backend.state)}</button><button className="icon-button theme-toggle" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="Toggle theme" title="Toggle theme">◐</button><button className="top-avatar" onClick={() => goToPage("Settings")} aria-label="Open settings">GC</button></div></header>
      {backend.state === "error" && page !== "Settings" && <div className="backend-problem" role="alert"><span><strong>GeoChronicle’s local service is not running.</strong> {backend.error}</span><span><button className="secondary-button" onClick={retryBackend}>Try again</button><button className="secondary-button" onClick={() => goToPage("Settings")}>Backups and status</button></span></div>}
      <Suspense fallback={<section className="content"><p role="status" className="welcome-subtitle">Opening…</p></section>}>
      {page === "Dashboard" && <Dashboard key={revision} onCreate={openNewProject} onOpenProject={openProject} onViewProjects={openProjects} onViewTemplates={() => goToPage("Templates")} />}
      {page === "Projects" && <ProjectWorkspace key={`${projectMode}:${projectId ?? "none"}`} initialView={projectMode} initialProjectId={projectId} onDataChanged={() => setRevision(value => value + 1)} onOpenContent={openContentForProject} />}
      {page === "Content Studio" && <ContentWorkspace key={projectId ?? "choose-project"} projectId={projectId} onSelectProject={openContentForProject} onOpenSettings={() => goToPage("Settings")} onBack={() => projectId ? openProject({ id: projectId } as Project) : openProjects()} />}
      {page === "Geographic Workspace" && <GeoWorkspace key={projectId ?? "choose-project"} projectId={projectId} onSelectProject={openPageForProject("Geographic Workspace")} onBack={backToProject} />}
      {page === "AI Studio" && <AiStudio key={projectId ?? "choose-project"} projectId={projectId} onSelectProject={openPageForProject("AI Studio")} onOpenSettings={() => goToPage("Settings")} onBack={backToProject} />}
      {page === "Create Video" && <ProductionWorkspace key={projectId ?? "choose-project"} projectId={projectId} render={renders.job} onRender={renders.watch} onSelectProject={openPageForProject("Create Video")} onBack={backToProject} />}
      {page === "Media Library" && <MediaLibraryPage key={projectId ?? "choose-project"} projectId={projectId} onSelectProject={openPageForProject("Media Library")} onBack={openProjects} />}
      {page === "Settings" && <Settings backend={backend} refresh={refreshBackend} retry={retryBackend} onRestored={status => { setBackend(status); setProjectId(undefined); setRevision(value => value + 1); }} />}
      {page === "Templates" && <Templates onCreated={project => { setRevision(value => value + 1); openPageForProject("Create Video")(project); }} />}
      </Suspense>
      <footer className="app-footer"><span><BrandMark /> GeoChronicle <i /> Local project workspace</span><span>{version && `Version ${version}`}</span></footer>
      {renders.finished && <div className={`render-toast ${renders.finished.status}`} role="status"><span>{renders.finished.status === "completed" ? `“${renders.finished.settings.timeline_name}” has finished rendering.` : `“${renders.finished.settings.timeline_name}” could not be rendered.`}</span><button className="secondary-button" onClick={() => { setProjectId(renders.finished!.project_id); setPage("Create Video"); renders.dismiss(); }}>Open</button><button className="secondary-button" onClick={renders.dismiss}>Dismiss</button></div>}
    </main>
  </div>;
}

export default App;
