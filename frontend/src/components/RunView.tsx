import { useEffect, useMemo, useState } from "react";
import { openRun } from "../App";
import { api } from "../api";
import { STATUS, formatDuration } from "../format";
import { AGENTS, progressFrom } from "../progress";
import { useRun } from "../useRun";
import { Claims } from "./Claims";
import { Progress } from "./Progress";
import { Report } from "./Report";
import { Sources } from "./Sources";

type Tab = "report" | "claims" | "sources" | "progress";

export function RunView({ id, onChange }: { id: string; onChange: () => void }) {
  const { run, events, error, resume, stop } = useRun(id, onChange);
  const [chosen, setChosen] = useState<Tab | null>(null);
  const [deleting, setDeleting] = useState(false);
  const active = run?.status === "queued" || run?.status === "running";
  const now = useClock(active);
  const progress = useMemo(() => progressFrom(events, active), [events, active]);

  if (!run) return <p className="loading">{error ?? "Opening"}</p>;

  const tabs: { id: Tab; name: string; ready: boolean }[] = [
    { id: "report", name: "Report", ready: !!run.report },
    { id: "claims", name: `Fact check${run.claims ? ` (${run.claims.length})` : ""}`, ready: !!run.claims },
    { id: "sources", name: `Sources${run.sources.length ? ` (${run.sources.length})` : ""}`, ready: run.sources.length > 0 },
    { id: "progress", name: "Progress", ready: true },
  ];
  const tab = chosen ?? (run.report ? "report" : "progress");

  async function remove() {
    await api.remove(id);
    onChange();
    openRun(null);
  }

  return (
    <article className="run">
      <header>
        <h1>{run.title ?? run.topic}</h1>
        <p className="meta">
          <span className={`status ${run.status}`}>{STATUS[run.status]}</span>
          <span>
            {active
              ? formatDuration(run.created_at, now)
              : run.finished_at && `Took ${formatDuration(run.created_at, Date.parse(run.finished_at))}`}
          </span>
          {run.demo && <span>Sample data</span>}
        </p>
        <div className="actions">
          {active && <button onClick={stop}>Stop</button>}
          {!active && run.status !== "done" && (
            <button className="primary" onClick={resume}>
              Resume
            </button>
          )}
          {run.report && (
            <a className="button" href={api.downloadUrl(id)} download>
              Download report
            </a>
          )}
          {deleting ? (
            <>
              <button className="danger" onClick={remove}>
                Delete for good
              </button>
              <button onClick={() => setDeleting(false)}>Keep it</button>
            </>
          ) : (
            <button onClick={() => setDeleting(true)}>Delete</button>
          )}
        </div>
      </header>

      {(error ?? (!active && run.error)) && (
        <p className="banner problem" role="alert">
          {error ?? run.error}
        </p>
      )}

      <ol className="track" aria-label="Agents">
        {AGENTS.map((agent) => {
          const { state, message, turns } = progress.agents[agent.id];
          return (
            <li key={agent.id} className={state}>
              <strong>
                {agent.name}
                {turns > 1 && <span className="turns"> ×{turns}</span>}
              </strong>
              <span>{message}</span>
              <span className="visually-hidden">{state}</span>
            </li>
          );
        })}
      </ol>

      <div className="tabs" role="tablist">
        {tabs.map((item) => (
          <button
            key={item.id}
            role="tab"
            id={`tab-${item.id}`}
            aria-selected={tab === item.id}
            aria-controls="panel"
            disabled={!item.ready}
            onClick={() => setChosen(item.id)}
          >
            {item.name}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="panel" aria-labelledby={`tab-${tab}`}>
        {tab === "report" && run.report && (
          <Report report={run.report} notes={run.notes ?? []} review={run.review} />
        )}
        {tab === "claims" && run.claims && <Claims claims={run.claims} />}
        {tab === "sources" && <Sources sources={run.sources} notes={run.notes ?? []} />}
        {tab === "progress" && (
          <Progress tasks={progress.tasks} events={events} usage={run.usage} active={active} />
        )}
      </div>
    </article>
  );
}

function useClock(ticking: boolean): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!ticking) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [ticking]);
  return now;
}
