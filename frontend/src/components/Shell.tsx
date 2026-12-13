import { Link, matchPath, Outlet, useLocation, useSearchParams } from "react-router-dom";
import { useEffect, useRef } from "react";
import { Compass, LibraryBig, Settings } from "lucide-react";
import { sourceSchema } from "../lib/contracts";
import { OpenRun } from "./OpenRun";
import { Commands } from "./Commands";
import { SessionControls } from "./SessionGate";

export function Shell() {
  const { pathname } = useLocation();
  const source = matchPath("/runs/:source/:id", pathname)?.params.source;
  const [params] = useSearchParams();
  const selected = sourceSchema.safeParse(source ?? params.get("source")).data ?? "fixture";
  const main = useRef<HTMLElement>(null);
  const previous = useRef(pathname);

  useEffect(() => {
    if (previous.current === pathname) return;
    previous.current = pathname;
    main.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [pathname]);

  return <>
    <a href="#main" className="skip-link">Skip to content</a>
    <header className="app-header">
      <div className="shell header-inner">
        <Link className="brand" to="/" aria-label="Market Scout home">
          <img src="/scout.svg" alt="" width="36" height="36" />
          <span>Market Scout</span>
        </Link>
        <nav aria-label="Main navigation" className="header-nav">
          <Link className="workspace-link" to="/" aria-current={pathname === "/" ? "page" : undefined}>
            <Compass size={16} aria-hidden="true" /> Workspace
          </Link>
          <Link className="workspace-link library-link" to="/library" aria-label="Saved briefs"
            aria-current={pathname === "/library" || pathname === "/compare" ? "page" : undefined}>
            <LibraryBig size={17} aria-hidden="true" /><span>Saved briefs</span>
          </Link>
          <Commands source={selected} />
          <OpenRun source={selected} />
          <Link className="icon-button settings-link" to="/settings" aria-label="Settings"
            aria-current={pathname === "/settings" ? "page" : undefined}>
            <Settings size={18} aria-hidden="true" />
          </Link>
          <SessionControls />
        </nav>
      </div>
    </header>
    <main id="main" ref={main} tabIndex={-1}><Outlet /></main>
    <footer className="app-footer">
      <div className="shell footer-inner">
        <span>Market Scout</span>
        <span>Talent market research from job-posting evidence</span>
      </div>
    </footer>
  </>;
}
