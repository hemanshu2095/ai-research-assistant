import type { AgentId, RunEvent, Task } from "./types";

export const AGENTS: { id: AgentId; name: string; job: string }[] = [
  { id: "planner", name: "Planner", job: "Splits the topic into questions" },
  { id: "research", name: "Research", job: "Searches the web and reads pages" },
  { id: "analysis", name: "Analysis", job: "Turns findings into claims" },
  { id: "fact_checker", name: "Fact checker", job: "Compares each claim with its source" },
  { id: "writer", name: "Writer", job: "Writes from checked claims only" },
  { id: "reviewer", name: "Reviewer", job: "Approves the report or sends it back" },
];

export type State = "waiting" | "working" | "done" | "stopped" | "failed";

export interface AgentProgress {
  state: State;
  message: string;
  turns: number;
}

export interface TaskProgress extends Task {
  state: State;
  message: string;
}

/** Works out where every agent and question stands from the events so far. */
export function progressFrom(events: RunEvent[], active: boolean) {
  const agents = Object.fromEntries(
    AGENTS.map((agent) => [agent.id, { state: "waiting", message: agent.job, turns: 0 }]),
  ) as Record<AgentId, AgentProgress>;
  const tasks = new Map<string, TaskProgress>();

  for (const event of events) {
    for (const task of event.data.tasks ?? []) {
      tasks.set(task.id, { ...task, state: "waiting", message: task.why });
    }
    const task = event.data.task ? tasks.get(event.data.task) : undefined;
    if (task) {
      task.message = event.kind === "start" ? "Starting" : event.message;
      if (event.kind === "done") task.state = "done";
      else if (event.kind === "error") task.state = "failed";
      else task.state = "working";
    }

    if (event.agent === "memory" || event.agent === "system") continue;
    const agent = agents[event.agent];
    if (event.agent === "research") {
      const all = [...tasks.values()];
      const finished = all.filter((t) => t.state === "done" || t.state === "failed").length;
      agent.state = finished === all.length ? "done" : "working";
      agent.message = `${finished} of ${all.length} questions finished`;
    } else if (event.kind === "start") {
      agent.state = "working";
      agent.message = event.message;
      agent.turns += 1;
    } else if (event.kind === "done") {
      agent.state = "done";
      agent.message = event.message;
    }
  }

  if (!active) {
    for (const item of [...Object.values(agents), ...tasks.values()]) {
      if (item.state === "working") item.state = "stopped";
    }
  }
  return { agents, tasks: [...tasks.values()] };
}
