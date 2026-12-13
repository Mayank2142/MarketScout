import { Activity, BadgeDollarSign, Layers3, ListChecks, X } from "lucide-react";
import { Component, lazy, Suspense, useCallback, useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { instrumentLayers, type InstrumentLayer } from "./layers";

const Scene = lazy(() => import("./Scene"));
const poster = new URL("../../assets/instrument.webp", import.meta.url).href;
const layerIcons = { demand: Activity, pay: BadgeDollarSign, skills: ListChecks };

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

export function Instrument({ onLayer }: { onLayer?: (layer: InstrumentLayer) => void } = {}) {
  const stage = useRef<HTMLDivElement>(null);
  const launchControl = useRef<HTMLButtonElement>(null);
  const layerGroup = useId();
  const [visible, setVisible] = useState(false);
  const [permitted, setPermitted] = useState(false);
  const [started, setStarted] = useState(false);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [exploded, setExploded] = useState(false);
  const [layer, setLayer] = useState<InstrumentLayer>("demand");
  const onReady = useCallback(() => setReady(true), []);
  const reset = useCallback(() => {
    setStarted(false);
    setReady(false);
    setExploded(false);
    setLayer("demand");
  }, []);
  const onFailure = useCallback(() => {
    if (stage.current?.contains(document.activeElement)) launchControl.current?.focus();
    reset();
    setFailed(true);
  }, [reset]);

  useEffect(() => {
    if (!stage.current) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const compact = window.matchMedia("(max-width: 760px), (pointer: coarse)");
    let intersecting = false;
    const sync = () => setVisible(intersecting && document.visibilityState === "visible");
    const observer = new IntersectionObserver(([entry]) => { intersecting = entry.isIntersecting; sync(); });
    observer.observe(stage.current);
    const preferences = () => {
      const blocked = motion.matches || compact.matches;
      setPermitted(!blocked);
      if (blocked) reset();
    };
    preferences();
    motion.addEventListener("change", preferences);
    compact.addEventListener("change", preferences);
    document.addEventListener("visibilitychange", sync);
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", sync);
      motion.removeEventListener("change", preferences);
      compact.removeEventListener("change", preferences);
    };
  }, [reset]);

  const showCanvas = started && permitted && !failed;
  const interactive = showCanvas && ready;
  const loading = showCanvas && !ready;
  const inspecting = interactive && exploded;
  const selected = instrumentLayers.find(({ id }) => id === layer) ?? instrumentLayers[0];
  const toggle = () => {
    if (failed || loading) return;
    if (interactive) {
      setExploded((current) => !current);
      return;
    }
    // Probe support before loading the scene.
    try {
      const context = document.createElement("canvas").getContext("webgl2");
      if (!context) {
        onFailure();
        return;
      }
      context.getExtension("WEBGL_lose_context")?.loseContext();
      setStarted(true);
    } catch {
      onFailure();
    }
  };

  return <div className="instrument" ref={stage} data-interactive={interactive} data-inspecting={inspecting}
    style={{ "--instrument-accent": selected.color } as CSSProperties}>
    <div className="instrument-grid" aria-hidden="true" />
    <img className="instrument-poster" src={poster} width="840" height="640" alt=""
      fetchPriority="high" aria-hidden="true" />
    {showCanvas && <div className="instrument-canvas" aria-hidden="true">
      <SceneBoundary onFailure={onFailure}>
        <Suspense fallback={null}>
          <Scene stage={stage} active={visible} exploded={exploded} layer={selected} onReady={onReady} onFailure={onFailure} />
        </Suspense>
      </SceneBoundary>
    </div>}
    <span className="instrument-cross instrument-cross-top" aria-hidden="true" />
    <span className="instrument-cross instrument-cross-bottom" aria-hidden="true" />
    {permitted && <div className="instrument-controls">
      <div className="instrument-toolbar">
        {inspecting && <fieldset className="instrument-layer-set">
          <legend className="sr-only">Evidence layer</legend>
          {instrumentLayers.map(({ id, label }) => {
            const Icon = layerIcons[id];
            return <label className="instrument-layer" key={id}>
              <input type="radio" className="sr-only" name={layerGroup} value={id}
                checked={layer === id} onClick={() => onLayer?.(id)} onChange={() => setLayer(id)} />
              <Icon size={14} aria-hidden="true" /> {label}
            </label>;
          })}
        </fieldset>}
        <button className="instrument-control" ref={launchControl} type="button" onClick={toggle}
          aria-disabled={loading || failed} aria-pressed={interactive ? exploded : undefined}>
          <Layers3 size={15} aria-hidden="true" />
          <span aria-live="polite">{failed ? "3D unavailable" : loading ? "Loading 3D…" : interactive ? "Inspect layers" : "Explore in 3D"}</span>
        </button>
        {showCanvas && <button type="button" className="instrument-control instrument-close" aria-label="Close 3D"
          title="Close 3D" onClick={() => { launchControl.current?.focus(); reset(); }}>
          <X size={16} aria-hidden="true" />
        </button>}
      </div>
      {inspecting && <p className="instrument-layer-description" role="status">{selected.description}</p>}
    </div>}
  </div>;
}
