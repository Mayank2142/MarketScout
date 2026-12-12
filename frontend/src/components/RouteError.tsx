import { ArrowLeft } from "lucide-react";
import { Component, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button } from "./ui/button";

export function MissingPage({ heading = "Page not found" }: { heading?: string }) {
  return <section className="shell blank-page">
    <h1>{heading}</h1>
    <p className="muted">Open a saved run or return to the workspace to start a search.</p>
    <Button asChild><Link to="/"><ArrowLeft size={16} aria-hidden="true" /> Workspace</Link></Button>
  </section>;
}

export class RouteError extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return <main className="shell blank-page">
      <h1>The workspace could not load</h1>
      <p className="muted">Reload the page to reconnect. A saved run can be reopened by its ID.</p>
      <Button variant="primary" onClick={() => window.location.reload()}>Reload workspace</Button>
    </main>;
  }
}
