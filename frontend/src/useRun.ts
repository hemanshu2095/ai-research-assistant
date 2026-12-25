import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { Run, RunEvent } from "./types";

/** Loads one run and follows its events until it stops. */
export function useRun(id: string, onChange: () => void) {
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [session, setSession] = useState(0);

  useEffect(() => {
    let closed = false;
    let timer: number | undefined;
    setEvents([]);

    const load = async () => {
      try {
        const loaded = await api.run(id);
        if (!closed) setRun(loaded);
      } catch (problem) {
        if (!closed) setError((problem as Error).message);
      }
    };
    // Finished steps arrive in bursts while a run is replayed, so one reload covers them all.
    const loadSoon = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(load, 150);
    };

    load();
    const stream = new EventSource(api.eventsUrl(id));
    stream.onmessage = (message) => {
      const event = JSON.parse(message.data) as RunEvent;
      setEvents((earlier) => [...earlier, event]);
      if (event.kind === "done" || event.agent === "system") loadSoon();
      if (event.agent === "planner" && event.kind === "done") onChange();
    };
    stream.addEventListener("end", () => {
      stream.close(); // otherwise the browser would reconnect for ever
      loadSoon();
      onChange();
    });

    return () => {
      closed = true;
      window.clearTimeout(timer);
      stream.close();
    };
  }, [id, session, onChange]);

  const resume = useCallback(async () => {
    try {
      setError(null);
      await api.resume(id);
      setSession((n) => n + 1);
      onChange();
    } catch (problem) {
      setError((problem as Error).message);
    }
  }, [id, onChange]);

  const stop = useCallback(async () => {
    try {
      await api.stop(id);
    } catch (problem) {
      setError((problem as Error).message);
    }
  }, [id]);

  return { run, events, error, resume, stop };
}
