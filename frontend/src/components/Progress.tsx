import { formatTime } from "../format";
import { AGENTS, type TaskProgress } from "../progress";
import type { Run, RunEvent } from "../types";

const NAMES: Record<string, string> = {
  ...Object.fromEntries(AGENTS.map((agent) => [agent.id, agent.name])),
  memory: "Memory",
  system: "System",
};

interface Props {
  tasks: TaskProgress[];
  events: RunEvent[];
  usage: Run["usage"];
  active: boolean;
}

export function Progress({ tasks, events, usage, active }: Props) {
  // The question list already shows what each researcher is doing now.
  const log = events.filter((event) => event.kind !== "verdict").reverse();
  return (
    <div className="progress">
      <section>
        <h2>Questions</h2>
        {tasks.length === 0 && <p className="empty">{active ? "The planner is working on them." : "None were planned."}</p>}
        <ul className="questions">
          {tasks.map((task) => (
            <li key={task.id} className={task.state}>
              <p>{task.question}</p>
              <span>
                {task.id.startsWith("R") && "Follow-up. "}
                {task.message}
              </span>
            </li>
          ))}
        </ul>
        {Object.keys(usage).length > 0 && (
          <>
            <h2>Tokens used</h2>
            <ul className="usage">
              {Object.entries(usage).map(([model, used]) => (
                <li key={model}>
                  {model}: {used.input_tokens.toLocaleString()} in, {used.output_tokens.toLocaleString()} out
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      <section>
        <h2>Log, newest first</h2>
        <ol className="log">
          {log.map((event) => (
            <li key={event.id} className={event.kind}>
              <time>{formatTime(event.created_at)}</time>
              <strong>{NAMES[event.agent]}</strong>
              <span>
                {event.data.task && <b>{event.data.task} </b>}
                {event.message}
              </span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
