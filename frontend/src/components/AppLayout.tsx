import { useEffect, useRef } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { Icon } from "./Icon";

const destinations = [
  { to: "/notes", label: "Notes", icon: "notes" },
  { to: "/graph", label: "Knowledge graph", icon: "graph" },
  { to: "/chat", label: "Ask your notes", icon: "chat" },
] as const;

export function AppLayout() {
  const { pathname } = useLocation();
  const mainRef = useRef<HTMLElement>(null);
  const previousPath = useRef(pathname);
  const current = destinations.find(({ to }) => pathname === to || pathname.startsWith(`${to}/`));
  const title = pathname === "/notes/new" ? "New note" : (current?.label ?? "Page not found");

  useEffect(() => {
    document.title = `${title} · Nodebook`;
    if (previousPath.current !== pathname) {
      mainRef.current?.focus();
      previousPath.current = pathname;
    }
  }, [pathname, title]);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content" onClick={() => mainRef.current?.focus()}>
        Skip to main content
      </a>
      <aside className="sidebar">
        <Link to="/notes" className="brand" aria-label="Nodebook home">
          <Icon name="graph" />
          <span>nodebook</span>
        </Link>
        <Link to="/notes/new" className="primary-button new-note">
          <Icon name="plus" />
          New note
        </Link>
        <nav aria-label="Main navigation" className="main-nav">
          {destinations.map(({ to, label, icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
            >
              <Icon name={icon} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <section className="recent-notes" aria-labelledby="recent-heading">
          <h2 id="recent-heading">Recently opened</h2>
          <p>No recently opened notes.</p>
        </section>
        <div className="privacy-card">
          <div>
            <Icon name="lock" />
            <strong>Private by design</strong>
          </div>
          <p>
            Your notes. Your decisions.
            <br />
            Your knowledge graph.
          </p>
        </div>
      </aside>
      <div className="workspace">
        <header className="workspace-header">
          <span>My workspace</span>
          <span aria-hidden="true">/</span>
          <span>{title}</span>
        </header>
        <main
          id="main-content"
          ref={mainRef}
          tabIndex={-1}
          aria-label={title}
          className="workspace-main"
        >
          <Outlet />
        </main>
      </div>
    </div>
  );
}
