import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { NewResearch } from "./components/NewResearch";
import { RunView } from "./components/RunView";
import { Sidebar } from "./components/Sidebar";
import type { RunSummary, Setup } from "./types";

const runInAddress = () => window.location.hash.match(/^#\/run\/([\w-]+)$/)?.[1] ?? null;

export function openRun(id: string | null) {
  window.location.hash = id ? `/run/${id}` : "/";
}

export function App() {
  const [runId, setRunId] = useState(runInAddress);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [offline, setOffline] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setRuns(await api.runs());
      setSetup(await api.setup());
      setOffline(null);
    } catch (problem) {
      setOffline((problem as Error).message);
    }
  }, []);

  useEffect(() => {
    refresh();
    const follow = () => setRunId(runInAddress());
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, [refresh]);

  return (
    <div className="app">
      <Sidebar runs={runs} current={runId} />
      <main>
        {offline && (
          <p className="banner problem" role="alert">
            {offline} <button onClick={refresh}>Try again</button>
          </p>
        )}
        {runId ? (
          <RunView key={runId} id={runId} onChange={refresh} />
        ) : (
          <NewResearch setup={setup} onChange={refresh} />
        )}
      </main>
    </div>
  );
}
