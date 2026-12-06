import type { ReactNode } from "react";
import { NavLink, useParams } from "react-router-dom";

function GridIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </svg>
  );
}

function BuildingIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 21V7l9-4 9 4v14" />
      <path d="M9 21v-6h6v6" />
      <path d="M9 9h.01M15 9h.01M9 13h.01M15 13h.01" />
    </svg>
  );
}

function StarIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <polygon points="12 2 15 9 22 9.5 17 14.5 18.5 22 12 18 5.5 22 7 14.5 2 9.5 9 9 12 2" />
    </svg>
  );
}

export default function Layout({ children }: { children: ReactNode }) {
  const { companyId } = useParams();

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <NavLink to="/companies" className="brand">
          <span className="brand-mark">BM</span>
          <span>BusinessMatch</span>
        </NavLink>
        <nav className="sidebar-nav">
          <NavLink to="/companies" end className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <GridIcon />
            Companies
          </NavLink>
          {companyId && (
            <>
              <NavLink to={`/companies/${companyId}`} end className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
                <BuildingIcon />
                Profile
              </NavLink>
              <NavLink
                to={`/companies/${companyId}/recommendations`}
                className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
              >
                <StarIcon />
                Recommended
              </NavLink>
            </>
          )}
        </nav>
      </aside>
      <div className="app-main">
        <main>{children}</main>
        <footer className="ogl-footer">
          Contains public sector information licensed under the Open Government Licence v3.0. Source: Contracts
          Finder via Open Contracting Partnership.
        </footer>
      </div>
    </div>
  );
}
