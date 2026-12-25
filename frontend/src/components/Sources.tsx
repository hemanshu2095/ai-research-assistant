import { webLink } from "../format";
import type { Note, Source } from "../types";

export function Sources({ sources, notes }: { sources: Source[]; notes: Note[] }) {
  const cited = new Map<number, number[]>();
  for (const note of notes) {
    for (const item of note.evidence) {
      cited.set(item.source, [...new Set([...(cited.get(item.source) ?? []), note.n])]);
    }
  }
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Page</th>
            <th>Published</th>
            <th>How it was used</th>
          </tr>
        </thead>
        <tbody>
          {sources.map((source) => (
            <tr key={source.n}>
              <td>
                <a href={webLink(source.url)} target="_blank" rel="noreferrer noopener">
                  {source.title}
                </a>
                <span className="url">{source.url}</span>
              </td>
              <td>{source.published?.slice(0, 16) ?? "Not given"}</td>
              <td>
                {cited.has(source.n)
                  ? `Cited in ${cited.get(source.n)!.length === 1 ? "note" : "notes"} ${cited.get(source.n)!.join(", ")}`
                  : source.read
                    ? "Read, not cited"
                    : "Found, not cited"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
