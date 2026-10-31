import {useState} from "react";
import {Link} from "react-router-dom";
import BrandMark from "../components/BrandMark.jsx";

export const SIDEBAR_PAGES = [
  {id: "project", label: "Your project", icon: "project"},
  {id: "add", label: "Add papers", icon: "add"},
  {id: "papers", label: "Papers", icon: "papers"},
  {id: "queue", label: "Audit queue", icon: "audit"},
];

function SidebarIcon({name}) {
  const paths = {
    project: <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></>,
    add: <><path d="M12 5v14M5 12h14" /></>,
    papers: <><path d="M7 3h10l4 4v14H7z" /><path d="M17 3v5h5M10 13h8M10 17h8" /><path d="M3 7v14h14" /></>,
    audit: <><path d="m4 12 5 5L20 6" /><path d="M4 4h7M4 20h7" /></>,
    key: <><circle cx="8" cy="15" r="4" /><path d="m11 12 9-9 2 2-2 2 2 2-3 3-2-2-3 3" /></>,
  };
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      {paths[name]}
    </svg>
  );
}

export default function AppShell({
  username,
  onHome,
  onLogout,
  activePage,
  onNavigate,
  headerSubtitle,
  children,
}) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => window.localStorage.getItem("sorot-main-sidebar-collapsed") === "true",
  );

  function toggleSidebar() {
    setSidebarCollapsed((collapsed) => {
      const next = !collapsed;
      window.localStorage.setItem("sorot-main-sidebar-collapsed", String(next));
      return next;
    });
  }

  return (
    <div className="app">
      <header className="app-header">
        <a href="/" className="brand" onClick={onHome}>
          <BrandMark />
          <span className="brand-name">Sorot</span>
        </a>
        {headerSubtitle ? <span className="app-header-context">{headerSubtitle}</span> : null}
        <div className="header-right">
          <span className="note">{username}</span>
          <button type="button" className="link" onClick={onLogout}>
            Sign out
          </button>
        </div>
      </header>
      <div className="app-body">
        <nav className={`sidebar ${sidebarCollapsed ? "is-collapsed" : ""}`} aria-label="Main">
          <div className="sidebar-head">
            <span className="sidebar-title">Workspace</span>
            <button
              type="button"
              className="sidebar-toggle"
              onClick={toggleSidebar}
              aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
              aria-expanded={!sidebarCollapsed}
              title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              <span aria-hidden="true">{sidebarCollapsed ? "›" : "‹"}</span>
            </button>
          </div>
          {SIDEBAR_PAGES.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`sidebar-link ${activePage === item.id ? "active" : ""}`}
              onClick={() => onNavigate(item.id)}
              aria-label={item.label}
              title={sidebarCollapsed ? item.label : undefined}
            >
              <SidebarIcon name={item.icon} />
              <span className="sidebar-link-label">{item.label}</span>
            </button>
          ))}
          <Link
            to="/settings/grokbot-api"
            className="sidebar-link"
            aria-label="Grokbot API"
            title={sidebarCollapsed ? "Grokbot API" : undefined}
          >
            <SidebarIcon name="key" />
            <span className="sidebar-link-label">Grokbot API</span>
          </Link>
        </nav>
        <main className="app-main">{children}</main>
      </div>
    </div>
  );
}
