import { type FormEvent, useState } from "react";
import { openRun } from "../App";
import { api } from "../api";
import { AGENTS } from "../progress";
import type { Depth, Setup } from "../types";

const DEPTHS: { id: Depth; name: string; about: string }[] = [
  { id: "quick", name: "Quick", about: "3 questions, one round" },
  { id: "standard", name: "Standard", about: "4 questions, then a second round to fill gaps" },
  { id: "deep", name: "Deep", about: "6 questions, up to three rounds and two revisions" },
];
const EXAMPLES = [
  "Latest developments in generative AI",
  "How sodium-ion batteries compare with lithium-ion",
  "India's plans for making semiconductors",
];

export function NewResearch({ setup, onChange }: { setup: Setup | null; onChange: () => void }) {
  const [typed, setTyped] = useState("");
  const [depth, setDepth] = useState<Depth>("standard");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const topic = setup?.demo_topic ?? typed;

  async function start(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { id } = await api.create(topic, depth);
      onChange();
      openRun(id);
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="new-research">
      <h1>What should the team look into?</h1>
      {setup?.demo && (
        <p className="banner">
          Demo mode is on. A scripted model works through sample pages, always on the same topic. To
          research anything else, add your keys to <code>.env</code> and set <code>DEMO_MODE=false</code>.
        </p>
      )}
      {setup && !setup.ready && (
        <p className="banner problem">
          No OpenAI key is set. Add <code>OPENAI_API_KEY</code> to <code>.env</code>, or set{" "}
          <code>DEMO_MODE=true</code> to try it without one. Then restart the server.
        </p>
      )}

      <form onSubmit={start}>
        <label htmlFor="topic">Topic or question</label>
        <textarea
          id="topic"
          rows={3}
          minLength={3}
          maxLength={500}
          required
          autoFocus
          readOnly={setup?.demo}
          value={topic}
          onChange={(event) => setTyped(event.target.value)}
          placeholder="Be specific: a period, a place or an angle gives better results"
        />
        {!setup?.demo && !typed && (
          <p className="examples">
            Try{" "}
            {EXAMPLES.map((example) => (
              <button type="button" key={example} onClick={() => setTyped(example)}>
                {example}
              </button>
            ))}
          </p>
        )}

        <fieldset>
          <legend>How far to go</legend>
          <div className="depths">
            {DEPTHS.map((option) => (
              <label key={option.id}>
                <input
                  type="radio"
                  name="depth"
                  checked={depth === option.id}
                  onChange={() => setDepth(option.id)}
                />
                <strong>{option.name}</strong>
                <span>{option.about}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {error && (
          <p className="banner problem" role="alert">
            {error}
          </p>
        )}
        <button className="primary" disabled={busy || !setup?.ready}>
          {busy ? "Starting" : "Start research"}
        </button>
      </form>

      <section className="team">
        <h2>Who does what</h2>
        <ol>
          {AGENTS.map((agent) => (
            <li key={agent.id}>
              <strong>{agent.name}</strong>
              <span>{agent.job}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
