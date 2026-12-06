import type { TabFilter } from "../api";

const TAB_LABELS: Record<TabFilter, string> = {
  all: "All",
  high_fit: "High Fit",
  closing_soon: "Closing Soon",
  needs_review: "Needs Review",
};

export default function Tabs({
  active,
  counts,
  onChange,
}: {
  active: TabFilter;
  counts: Record<TabFilter, number>;
  onChange: (tab: TabFilter) => void;
}) {
  return (
    <div className="tabs">
      {(Object.keys(TAB_LABELS) as TabFilter[]).map((tab) => (
        <button key={tab} className={`tab ${active === tab ? "active" : ""}`} onClick={() => onChange(tab)}>
          {TAB_LABELS[tab]} <span className="tab-count">{counts[tab]}</span>
        </button>
      ))}
    </div>
  );
}
