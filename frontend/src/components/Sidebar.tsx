import { STATUS, formatDay } from "../format";
import type { RunSummary } from "../types";

export function Sidebar({ runs, current }: { runs: RunSummary[]; current: string | null }) {
  return (
    <aside>
      <a className="brand" href="#/">
        Research Assistant
      </a>
      <a className="new" href="#/" aria-current={current ? undefined : "page"}>
        New research
      </a>
      <nav aria-label="Past research">
        {runs.length === 0 && <p className="empty">Your research will be listed here.</p>}
        <ul>
          {runs.map((run) => (
            <li key={run.id}>
              <a href={`#/run/${run.id}`} aria-current={run.id === current ? "page" : undefined}>
                <span className="topic">{run.title ?? run.topic}</span>
                <span className="when">
                  {run.status === "done" ? formatDay(run.created_at) : STATUS[run.status]}
                </span>
              </a>
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );
}
