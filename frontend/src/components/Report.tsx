import { useEffect, useMemo, useState } from "react";
import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { webLink } from "../format";
import type { Confidence, Note, Review } from "../types";

const PLUGINS = [remarkGfm];

/** Splits a report into sections, so that each one can sit beside its notes. */
export function splitSections(markdown: string): string[] {
  return markdown.split(/\n(?=##\s)/).filter((section) => section.trim());
}

const citedIn = (text: string) => new Set([...text.matchAll(/#note-(\d+)/g)].map((m) => Number(m[1])));

/** Gives every note one place: the first section that cites it. The summary repeats what later
 *  sections explain, so its notes go there when they can. */
function placeNotes(sections: string[], notes: Note[]) {
  const cited = sections.map(citedIn);
  const isSummary = sections.map((text) => /^##\s+summary/i.test(text));
  return sections.map((text, i) => ({
    text,
    notes: notes.filter((note) => {
      const places = cited.flatMap((set, at) => (set.has(note.n) ? [at] : []));
      return (places.find((at) => !isSummary[at]) ?? places[0]) === i;
    }),
  }));
}

export function Report({ report, notes, review }: { report: string; notes: Note[]; review: Review | null }) {
  const [active, setActive] = useState<number | null>(null);

  const rows = useMemo(() => placeNotes(splitSections(report), notes), [report, notes]);

  useEffect(() => {
    document.getElementById(`note-${active}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [active]);

  const components: Components = useMemo(
    () => ({
      a({ href, children }) {
        const n = Number(href?.match(/^#note-(\d+)$/)?.[1]);
        // Every source goes through a checked note, so any other link was made up and stays text.
        if (!n) return <>{children}</>;
        return (
          <button
            className="cite"
            aria-label={`Note ${n}`}
            aria-expanded={active === n}
            onClick={() => setActive(active === n ? null : n)}
          >
            {n}
          </button>
        );
      },
    }),
    [active],
  );

  return (
    <>
      <div className="sheet">
        {rows.map((row, i) => (
          <div className="row" key={i}>
            <div className="text">
              <Markdown remarkPlugins={PLUGINS} components={components} disallowedElements={["img"]}>
                {row.text}
              </Markdown>
            </div>
            <div className="margin">
              {row.notes.map((note) => (
                <MarginNote
                  key={note.n}
                  note={note}
                  active={active === note.n}
                  onClose={() => setActive(null)}
                />
              ))}
            </div>
          </div>
        ))}
      </div>
      {review && <Verdict review={review} />}
    </>
  );
}

const CONFIDENCE: Record<Confidence, string> = {
  high: "Found on more than one site",
  medium: "Checked against the source",
  low: "Narrowed to fit the source",
  none: "",
};

function MarginNote({ note, active, onClose }: { note: Note; active: boolean; onClose: () => void }) {
  return (
    <div className={`note ${note.confidence} ${active ? "active" : ""}`} id={`note-${note.n}`}>
      <p className="checked">
        <span className="n">{note.n}</span> {CONFIDENCE[note.confidence]}
      </p>
      <button className="close" onClick={onClose}>
        Close
      </button>
      {note.evidence.map((item, i) => (
        <blockquote key={i}>
          <p>“{item.quote}”</p>
          <a href={webLink(item.url)} target="_blank" rel="noreferrer noopener">
            {item.site}
          </a>
        </blockquote>
      ))}
    </div>
  );
}

const SCORES = ["coverage", "accuracy", "clarity", "structure"] as const;

function Verdict({ review }: { review: Review }) {
  return (
    <section className="review">
      <h2>{review.approved ? "The reviewer approved this report" : "The reviewer left open issues"}</h2>
      <p>
        {review.comment}
        {review.revisions > 0 && ` The draft was revised ${review.revisions === 1 ? "once" : `${review.revisions} times`} first.`}
      </p>
      <dl>
        {SCORES.map((name) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>
              <meter min={0} max={5} value={review.scores[name]} aria-label={name} /> {review.scores[name]} of 5
            </dd>
          </div>
        ))}
      </dl>
      {review.issues.length > 0 && (
        <ul>
          {review.issues.map((issue, i) => (
            <li key={i}>
              {issue.severity === "must_fix" && <strong>Important: </strong>}
              {issue.problem}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
