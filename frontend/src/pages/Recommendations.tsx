import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import {
  api,
  type RankingMethod,
  type RecommendationsResponse,
  type SortOrder,
  type StatusFilter,
  type TabFilter,
} from "../api";
import MatchTable from "../components/MatchTable";
import Pagination from "../components/Pagination";
import StatCard from "../components/StatCard";
import Tabs from "../components/Tabs";

const CLOSING_SOON_DAYS = 30;

function SearchIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="11" cy="11" r="7" />
      <line x1="21" y1="21" x2="16.65" y2="16.65" />
    </svg>
  );
}

function ExportIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="7 10 12 15 17 10" />
      <line x1="12" y1="15" x2="12" y2="3" />
    </svg>
  );
}

export default function Recommendations() {
  const { companyId } = useParams<{ companyId: string }>();
  const [method, setMethod] = useState<RankingMethod>("semantic");
  const [status, setStatus] = useState<StatusFilter>("open");
  const [tab, setTab] = useState<TabFilter>("all");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [buyer, setBuyer] = useState("");
  const [sort, setSort] = useState<SortOrder>("relevance");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<RecommendationsResponse | null>(null);

  // Debounce the free-text search box before it hits the API.
  useEffect(() => {
    const id = setTimeout(() => {
      setSearch(searchInput);
      setPage(1);
    }, 300);
    return () => clearTimeout(id);
  }, [searchInput]);

  useEffect(() => {
    if (!companyId) return;
    let cancelled = false;
    api
      .getRecommendations(companyId, { method, status, tab, search, category, buyer, sort, page })
      .then((response) => {
        if (!cancelled) setData(response);
      });
    return () => {
      cancelled = true;
    };
  }, [companyId, method, status, tab, search, category, buyer, sort, page]);

  if (!companyId) return null;

  function changeTab(nextTab: TabFilter) {
    setTab(nextTab);
    setPage(1);
  }

  function changeMethod(nextMethod: RankingMethod) {
    setMethod(nextMethod);
    setPage(1);
  }

  function changeStatus(nextStatus: StatusFilter) {
    setStatus(nextStatus);
    setPage(1);
  }

  const counts = data?.counts ?? { all: 0, high_fit: 0, closing_soon: 0, needs_review: 0 };
  const scopeLabel = status === "open" ? "open" : status === "closed" ? "closed" : "open and closed";

  return (
    <>
      <div className="page-header-row">
        <div>
          <h1>Recommended Tenders</h1>
          <p className="page-sub">
            Tenders ranked against each of this company&rsquo;s services (or, if it lists none, its description and
            confirmed labels).
          </p>
        </div>
        <div className="search-input-wrap">
          <SearchIcon />
          <input
            type="text"
            placeholder="Search tenders or buyers..."
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
          />
        </div>
      </div>

      <p className="method-toggle">
        Ranking method:
        <button className={method === "semantic" ? "active" : ""} onClick={() => changeMethod("semantic")}>
          Semantic
        </button>
        &middot;
        <button className={method === "keyword" ? "active" : ""} onClick={() => changeMethod("keyword")}>
          Keyword (TF-IDF)
        </button>
      </p>

      <p className="score-note">
        <strong>Relevance (0–100)</strong> shows how closely each tender&rsquo;s text matches this company&rsquo;s
        profile. It is not a prediction of winning: price, competition and eligibility aren&rsquo;t part of the score.
        {data && data.min_relevance > 0 && <> Tenders with relevance below {data.min_relevance} are left out.</>}
      </p>

      <div className="stat-row">
        <StatCard label="Total matches" value={counts.all} sub={`${scopeLabel[0].toUpperCase()}${scopeLabel.slice(1)} tenders ranked for this profile`} />
        <StatCard
          label="High fit"
          value={counts.high_fit}
          sub={data ? `Relevance above ${data.high_fit_min_relevance}` : "Relevance above threshold"}
        />
        <StatCard label="Closing soon" value={counts.closing_soon} sub={`Within ${CLOSING_SOON_DAYS} days`} />
        <StatCard label="Needs review" value={counts.needs_review} sub="Missing data from the source notice" />
      </div>

      <Tabs active={tab} counts={counts} onChange={changeTab} />

      <div className="filter-bar">
        <select
          className="select-input"
          value={status}
          onChange={(e) => changeStatus(e.target.value as StatusFilter)}
        >
          <option value="open">Open tenders</option>
          <option value="closed">Closed tenders</option>
          <option value="all">Open + closed</option>
        </select>

        <select
          className="select-input"
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All Categories</option>
          {data?.categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>

        <select
          className="select-input"
          value={buyer}
          onChange={(e) => {
            setBuyer(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All Buyers</option>
          {data?.buyers.map((b) => (
            <option key={b} value={b}>
              {b}
            </option>
          ))}
        </select>

        <select
          className="select-input"
          value={sort}
          onChange={(e) => {
            setSort(e.target.value as SortOrder);
            setPage(1);
          }}
        >
          <option value="relevance">Sort: Relevance</option>
          <option value="deadline">Sort: Deadline (soonest)</option>
        </select>

        <a
          className="btn toolbar-right"
          href={api.exportUrl(companyId, { method, status, tab, search, category, buyer, sort })}
        >
          <ExportIcon /> Export
        </a>
      </div>

      {data ? (
        <>
          <MatchTable rows={data.rows} />
          {data.rows.length > 0 && (
            <Pagination
              page={data.page}
              totalPages={data.total_pages}
              rangeStart={data.range_start}
              rangeEnd={data.range_end}
              total={data.total_filtered}
              onChange={setPage}
            />
          )}
        </>
      ) : (
        <p className="loading-state">Loading…</p>
      )}
    </>
  );
}
