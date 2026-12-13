import { QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { MissingPage, RouteError } from "./components/RouteError";
import { makeQueryClient, SessionGate } from "./components/SessionGate";
import { Shell } from "./components/Shell";
import { Loading } from "./components/ui/feedback";
import { runPath } from "./lib/api";
import { normalizeRunId, sourceSchema, workspaceSource } from "./lib/contracts";
import Workspace from "./pages/Workspace";
import "./styles/projects.css";

const RunPage = lazy(() => import("./pages/Run"));
const ProjectsPage = lazy(() => import("./pages/Projects"));
const ReviewPage = lazy(() => import("./pages/Review"));
const WatchesPage = lazy(() => import("./pages/Watches"));
const LibraryPage = lazy(() => import("./pages/Library"));
const ComparePage = lazy(() => import("./pages/Compare"));
const SettingsPage = lazy(() => import("./pages/Settings"));
const client = makeQueryClient();

function Entry() {
  const [params] = useSearchParams();
  const id = params.get("run");
  if (!id) return <Workspace />;
  const source = sourceSchema.safeParse(params.get("source") ?? workspaceSource());
  const run = normalizeRunId(id);
  return run && source.success ? <Navigate replace to={runPath(source.data, run)} /> : <MissingPage heading="Invalid saved run link" />;
}

export default function App() {
  return <RouteError><QueryClientProvider client={client}>
    <SessionGate><BrowserRouter>
      <Suspense fallback={<div className="shell"><Loading label="Opening workspace…" /></div>}>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Entry />} />
            <Route path="projects/:projectId?" element={<ProjectsPage />} />
            <Route path="review/:memoId?" element={<ReviewPage />} />
            <Route path="library" element={<LibraryPage />} />
            <Route path="watches/:watchId?" element={<WatchesPage />} />
            <Route path="compare" element={<ComparePage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="runs/:source/:id" element={<RunPage />} />
            <Route path="*" element={<MissingPage />} />
          </Route>
        </Routes>
      </Suspense>
    </BrowserRouter></SessionGate>
  </QueryClientProvider></RouteError>;
}
