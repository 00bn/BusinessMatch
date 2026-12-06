export interface CompanySummary {
  id: string;
  name: string;
  description: string;
}

export interface Label {
  id: string;
  value: string;
  suggested: boolean;
  confirmed: boolean;
}

export type LabelType = "sector" | "activity" | "capability" | "keyword";

export interface CompanyDetail {
  id: string;
  name: string;
  description: string;
  /** One service per entry. When non-empty, these drive tender matching. */
  services: string[];
  labels: Record<LabelType, Label[]>;
}

export interface TenderMatch {
  tender_id: string;
  ocid: string;
  title: string;
  buyer: string | null;
  value: number | null;
  currency: string | null;
  deadline: string | null;
  source_url: string | null;
  missing_fields: string[];
  /** Raw ranker similarity; display `relevance` instead. */
  score: number;
  /** 0-100 relevance to the profile. Not a probability of winning. */
  relevance: number;
  /** Description passage that matched best (semantic method only). */
  matched_on: string | null;
  category: string;
  is_open: boolean;
  is_high_fit: boolean;
  is_closing_soon: boolean;
  days_left: number | null;
}

export interface RecommendationsResponse {
  counts: { all: number; high_fit: number; closing_soon: number; needs_review: number };
  categories: string[];
  buyers: string[];
  page: number;
  total_pages: number;
  total_filtered: number;
  page_size: number;
  range_start: number;
  range_end: number;
  /** A row is high fit when its relevance is above this. */
  high_fit_min_relevance: number;
  /** Tenders below this relevance are left out (0 = none left out). */
  min_relevance: number;
  rows: TenderMatch[];
}

export type RankingMethod = "semantic" | "keyword";
export type StatusFilter = "open" | "closed" | "all";
export type TabFilter = "all" | "high_fit" | "closing_soon" | "needs_review";
export type SortOrder = "relevance" | "deadline";

export interface RecommendationsQuery {
  method?: RankingMethod;
  status?: StatusFilter;
  tab?: TabFilter;
  search?: string;
  category?: string;
  buyer?: string;
  sort?: SortOrder;
  page?: number;
  page_size?: number;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${body}`);
  }
  return response.json() as Promise<T>;
}

function toQueryString(query: RecommendationsQuery): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== "") {
      params.set(key, String(value));
    }
  }
  const qs = params.toString();
  return qs ? `?${qs}` : "";
}

export const api = {
  listCompanies: () => request<CompanySummary[]>("/api/companies"),

  createCompany: (name: string, description: string) =>
    request<CompanySummary>("/api/companies", {
      method: "POST",
      body: JSON.stringify({ name, description }),
    }),

  getCompany: (id: string) => request<CompanyDetail>(`/api/companies/${id}`),

  updateCompany: (id: string, name: string, description: string, services: string[]) =>
    request<CompanyDetail>(`/api/companies/${id}`, {
      method: "PUT",
      body: JSON.stringify({ name, description, services }),
    }),

  confirmLabels: (id: string, confirmedIds: string[]) =>
    request<CompanyDetail>(`/api/companies/${id}/confirm`, {
      method: "POST",
      body: JSON.stringify({ confirmed_ids: confirmedIds }),
    }),

  getRecommendations: (companyId: string, query: RecommendationsQuery) =>
    request<RecommendationsResponse>(
      `/api/companies/${companyId}/recommendations${toQueryString(query)}`
    ),

  exportUrl: (companyId: string, query: RecommendationsQuery) =>
    `/api/companies/${companyId}/recommendations/export${toQueryString(query)}`,
};
