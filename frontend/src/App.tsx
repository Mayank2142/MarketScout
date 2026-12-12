import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { MissingPage, RouteError } from "./components/RouteError";
import { Shell } from "./components/Shell";
import { Loading } from "./components/ui/feedback";
import { ApiError, runPath } from "./lib/api";
import { normalizeRunId, sourceSchema } from "./lib/contracts";
import Workspace from "./pages/Workspace";

const RunPage = lazy(() => import("./pages/Run"));
const client = new QueryClient({
  defaultOptions: {
    queries: { retry: (count, error) => error instanceof ApiError && (error.status === 0 || error.status >= 500) && error.status !== 503 && count < 1 },
    mutations: { retry: false },
  },
});

function Entry() {
  const [params] = useSearchParams();
  const id = params.get("run");
  if (!id) return <Workspace />;
  const source = sourceSchema.safeParse(params.get("source") ?? "fixture");
  const run = normalizeRunId(id);
  return run && source.success ? <Navigate replace to={runPath(source.data, run)} /> : <MissingPage heading="Invalid saved run link" />;
}

export default function App() {
  return <RouteError><QueryClientProvider client={client}>
    <BrowserRouter>
      <Suspense fallback={<div className="shell"><Loading label="Opening workspace…" /></div>}>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Entry />} />
            <Route path="runs/:source/:id" element={<RunPage />} />
            <Route path="*" element={<MissingPage />} />
          </Route>
        </Routes>
      </Suspense>
    </BrowserRouter>
  </QueryClientProvider></RouteError>;
}
