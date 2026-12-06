import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type CompanySummary } from "../api";

export default function CompaniesList() {
  const [companies, setCompanies] = useState<CompanySummary[] | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    api.listCompanies().then(setCompanies);
  }, []);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setCreating(true);
    try {
      const company = await api.createCompany(name, description);
      navigate(`/companies/${company.id}`);
    } finally {
      setCreating(false);
    }
  }

  return (
    <>
      <h1>Companies</h1>
      <p className="page-sub">Pick a company to edit its profile or view its matching tenders.</p>

      {companies === null ? (
        <p className="loading-state">Loading…</p>
      ) : companies.length > 0 ? (
        <ul className="company-list">
          {companies.map((company) => (
            <li key={company.id}>
              <strong>{company.name}</strong>
              <Link to={`/companies/${company.id}`}>Profile</Link>
              <Link to={`/companies/${company.id}/recommendations`}>Recommendations</Link>
            </li>
          ))}
        </ul>
      ) : (
        <p>No companies yet.</p>
      )}

      <h2>Add a company</h2>
      <form onSubmit={handleCreate}>
        <label htmlFor="name">Company name</label>
        <input id="name" type="text" value={name} onChange={(e) => setName(e.target.value)} required />

        <label htmlFor="description">Company description</label>
        <textarea id="description" rows={6} value={description} onChange={(e) => setDescription(e.target.value)} />

        <button type="submit" disabled={creating}>
          {creating ? "Creating…" : "Create"}
        </button>
      </form>
    </>
  );
}
