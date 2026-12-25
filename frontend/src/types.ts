export type Depth = "quick" | "standard" | "deep";
export type RunStatus = "queued" | "running" | "done" | "failed" | "cancelled" | "interrupted";
export type Verdict = "supported" | "partly" | "unsupported" | "contradicted";
export type Confidence = "high" | "medium" | "low" | "none";

export interface Setup {
  ready: boolean;
  demo: boolean;
  demo_topic: string | null;
  tavily_key: boolean;
  model: string;
  smart_model: string;
}

export interface RunSummary {
  id: string;
  topic: string;
  title: string | null;
  depth: Depth;
  status: RunStatus;
  demo: boolean;
  created_at: string;
  finished_at: string | null;
}

export interface Task {
  id: string;
  question: string;
  why: string;
}

export interface Evidence {
  source: number;
  title: string;
  url: string;
  site: string;
  published: string | null;
  quote: string;
}

export interface Claim {
  id: string;
  text: string;
  original?: string;
  theme: string;
  importance: "high" | "medium" | "low";
  verdict: Verdict;
  reason: string;
  confidence: Confidence;
  evidence: Evidence[];
}

export interface Note {
  n: number;
  claim: string;
  confidence: Confidence;
  evidence: Evidence[];
}

export interface Review {
  scores: Record<"coverage" | "accuracy" | "clarity" | "structure", number>;
  issues: { severity: "must_fix" | "minor"; problem: string; fix: string }[];
  comment: string;
  approved: boolean;
  revisions: number;
}

export interface Source {
  n: number;
  url: string;
  title: string;
  published: string | null;
  read: boolean;
}

export interface Run extends RunSummary {
  plan: { title: string; sections: string[]; questions: Task[] } | null;
  claims: Claim[] | null;
  review: Review | null;
  report: string | null;
  notes: Note[] | null;
  error: string | null;
  usage: Record<string, { input_tokens: number; output_tokens: number }>;
  sources: Source[];
}

export type AgentId = "planner" | "research" | "analysis" | "fact_checker" | "writer" | "reviewer";

export interface RunEvent {
  id: number;
  agent: AgentId | "memory" | "system";
  kind: string;
  message: string;
  data: {
    task?: string;
    tasks?: Task[];
    findings?: number;
    verdict?: Verdict;
    [key: string]: unknown;
  };
  created_at: string;
}
