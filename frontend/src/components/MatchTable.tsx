import type { TenderMatch } from "../api";

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

export default function MatchTable({ rows }: { rows: TenderMatch[] }) {
  if (rows.length === 0) {
    return (
      <div className="match-table-wrap empty-state">
        No matching tenders in this view. Try a different tab or filter, or confirm more labels on the profile
        page.
      </div>
    );
  }

  return (
    <div className="match-table-wrap">
      <table className="match-table">
        <thead>
          <tr>
            <th>Tender Title</th>
            <th>Buyer / Organization</th>
            <th>Category</th>
            <th title="How closely the tender's text matches this profile, 0-100. Not a prediction of winning.">
              Relevance
            </th>
            <th>Status</th>
            <th>Deadline</th>
            <th>Data Quality</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.tender_id}>
              <td>
                <span className="tender-title">{row.title}</span>
                <span className="tender-ref">{row.ocid}</span>
                {row.matched_on && (
                  <span className="matched-on" title={row.matched_on}>
                    <span className="matched-on-label">Matched on:</span> “{row.matched_on}”
                  </span>
                )}
              </td>
              <td>{row.buyer ?? "Not stated"}</td>
              <td>{row.category}</td>
              <td className="score-cell">
                <div className="score-value">
                  {row.relevance}
                  <span className="score-scale">/100</span>
                </div>
                <div className="score-bar">
                  <div className="score-bar-fill" style={{ width: `${row.relevance}%` }} />
                </div>
              </td>
              <td>
                {row.is_open ? (
                  <span className="badge badge-good">
                    <span className="badge-dot" />
                    Open
                  </span>
                ) : (
                  <span className="badge badge-neutral">
                    <span className="badge-dot" />
                    Closed
                  </span>
                )}
              </td>
              <td>
                {row.deadline ? (
                  <>
                    {formatDate(row.deadline)}
                    {row.is_open && (
                      <span className={`deadline-days ${row.is_closing_soon ? "soon" : ""}`}>
                        {row.days_left} days left
                      </span>
                    )}
                  </>
                ) : (
                  <span className="tender-ref">Not stated</span>
                )}
              </td>
              <td>
                {row.missing_fields.length > 0 ? (
                  <span className="badge badge-warn">
                    <span className="badge-dot" />
                    Missing: {row.missing_fields.join(", ")}
                  </span>
                ) : (
                  <span className="badge badge-good">
                    <span className="badge-dot" />
                    Complete
                  </span>
                )}
              </td>
              <td>
                {row.source_url ? (
                  <a className="btn" href={row.source_url} target="_blank" rel="noopener noreferrer">
                    View
                  </a>
                ) : (
                  <span className="tender-ref">No link</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
