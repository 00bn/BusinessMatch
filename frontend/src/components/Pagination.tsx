export default function Pagination({
  page,
  totalPages,
  rangeStart,
  rangeEnd,
  total,
  onChange,
}: {
  page: number;
  totalPages: number;
  rangeStart: number;
  rangeEnd: number;
  total: number;
  onChange: (page: number) => void;
}) {
  const pages = Array.from({ length: totalPages }, (_, i) => i + 1);

  return (
    <div className="pagination">
      <span>
        Showing {rangeStart}–{rangeEnd} of {total} results
      </span>
      <div className="pagination-links">
        <button disabled={page <= 1} onClick={() => onChange(page - 1)}>
          &lsaquo;
        </button>
        {pages.map((p) => (
          <button key={p} className={p === page ? "current" : ""} onClick={() => onChange(p)}>
            {p}
          </button>
        ))}
        <button disabled={page >= totalPages} onClick={() => onChange(page + 1)}>
          &rsaquo;
        </button>
      </div>
    </div>
  );
}
