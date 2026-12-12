import { Layers3 } from "lucide-react";
import { Component, lazy, Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from "react";

const Scene = lazy(() => import("./Scene"));
const poster = new URL("../../assets/instrument.webp", import.meta.url).href;

class SceneBoundary extends Component<{ children: ReactNode; onFailure: () => void }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch() {
    this.props.onFailure();
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}

export function Instrument() {
  const stage = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  const [permitted, setPermitted] = useState(false);
  const [started, setStarted] = useState(false);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [exploded, setExploded] = useState(false);
  const onReady = useCallback(() => setReady(true), []);
  const onFailure = useCallback(() => setFailed(true), []);

  useEffect(() => {
    if (!stage.current) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce), (max-width: 760px), (pointer: coarse)");
    let intersecting = false;
    const sync = () => setVisible(intersecting && document.visibilityState === "visible");
    const observer = new IntersectionObserver(([entry]) => { intersecting = entry.isIntersecting; sync(); });
    observer.observe(stage.current);
    const preferences = () => {
      setPermitted(!motion.matches);
      if (motion.matches) setReady(false);
    };
    preferences();
    motion.addEventListener("change", preferences);
    document.addEventListener("visibilitychange", sync);
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", sync);
      motion.removeEventListener("change", preferences);
    };
  }, []);

  const showCanvas = started && permitted && !failed;
  const interactive = showCanvas && ready;
  const loading = showCanvas && !ready;
  const toggle = () => {
    if (failed || loading) return;
    if (interactive) {
      setExploded(!exploded);
      return;
    }
    // Probe support before loading the scene.
    const context = document.createElement("canvas").getContext("webgl2");
    if (!context) {
      setFailed(true);
      return;
    }
    context.getExtension("WEBGL_lose_context")?.loseContext();
    setStarted(true);
  };

  return <div className="instrument" ref={stage} data-interactive={interactive ? "true" : "false"}>
    <div className="instrument-grid" aria-hidden="true" />
    <img className="instrument-poster" src={poster} width="840" height="640" alt=""
      fetchPriority="high" aria-hidden="true" />
    {showCanvas && <div className="instrument-canvas" aria-hidden="true">
      <SceneBoundary onFailure={onFailure}>
        <Suspense fallback={null}>
          <Scene stage={stage} active={visible} exploded={exploded} onReady={onReady} onFailure={onFailure} />
        </Suspense>
      </SceneBoundary>
    </div>}
    <span className="instrument-cross instrument-cross-top" aria-hidden="true" />
    <span className="instrument-cross instrument-cross-bottom" aria-hidden="true" />
    {permitted && <button className="instrument-control" type="button" onClick={toggle}
      aria-disabled={loading || failed} aria-pressed={interactive ? exploded : undefined}>
      <Layers3 size={15} aria-hidden="true" />
      <span aria-live="polite">{failed ? "3D unavailable" : loading ? "Loading 3D…" : interactive ? "Inspect layers" : "Explore in 3D"}</span>
    </button>}
  </div>;
}
