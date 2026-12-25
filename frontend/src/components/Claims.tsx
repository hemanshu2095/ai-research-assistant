import { VERDICT, webLink } from "../format";
import type { Claim } from "../types";

const ORDER = { contradicted: 0, unsupported: 0, partly: 1, supported: 2 };

export function Claims({ claims }: { claims: Claim[] }) {
  const kept = claims.filter((c) => c.verdict === "supported" || c.verdict === "partly").length;
  // Problems come first: they are what a reader most needs to see.
  const sorted = [...claims].sort((a, b) => ORDER[a.verdict] - ORDER[b.verdict]);
  return (
    <div className="claims">
      <p className="lead">
        {kept} of {claims.length} claims held up. Only those could be used in the report.
      </p>
      <ul>
        {sorted.map((claim) => (
          <li key={claim.id} className={claim.verdict}>
            <span className="mark" aria-hidden="true">
              {VERDICT[claim.verdict].mark}
            </span>
            <div>
              <p className="claim">
                {claim.original && <del>{claim.original}</del>}
                {claim.text}
              </p>
              <p className="reason">
                <strong>{VERDICT[claim.verdict].label}.</strong> {claim.reason}
              </p>
              {claim.evidence.map((item, i) => (
                <p className="evidence" key={i}>
                  <q>{item.quote}</q>{" "}
                  <a href={webLink(item.url)} target="_blank" rel="noreferrer noopener">
                    {item.site}
                  </a>
                </p>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
