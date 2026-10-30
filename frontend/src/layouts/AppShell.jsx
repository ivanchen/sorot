import {Link} from "react-router-dom";

export const SIDEBAR_PAGES = [
  {id: "project", label: "Your project"},
  {id: "add", label: "Add papers"},
  {id: "papers", label: "Papers"},
  {id: "queue", label: "Audit queue"},
];

export default function AppShell({
  username,
  onHome,
  onLogout,
  activePage,
  onNavigate,
  headerSubtitle,
  children,
}) {
  return (
    <div className="app">
      <header className="app-header">
        <a href="/" className="brand" onClick={onHome}>
          <span className="brand-mark" aria-hidden="true">
            S
          </span>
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
        <nav className="sidebar" aria-label="Main">
          {SIDEBAR_PAGES.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`sidebar-link ${activePage === item.id ? "active" : ""}`}
              onClick={() => onNavigate(item.id)}
            >
              {item.label}
            </button>
          ))}
          <Link to="/settings/grokbot-api" className="sidebar-link">
            Grokbot API
          </Link>
        </nav>
        <main className="app-main">{children}</main>
      </div>
    </div>
  );
}
