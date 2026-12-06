import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type CompanyDetail, type LabelType } from "../api";

const LABEL_TYPES: LabelType[] = ["sector", "activity", "capability", "keyword"];

export default function CompanyProfile() {
  const { companyId } = useParams<{ companyId: string }>();
  const [company, setCompany] = useState<CompanyDetail | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  // Edited as one service per line; the API stores a list.
  const [servicesText, setServicesText] = useState("");
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [saving, setSaving] = useState(false);
  const [confirming, setConfirming] = useState(false);

  function applyCompany(detail: CompanyDetail) {
    setCompany(detail);
    setName(detail.name);
    setDescription(detail.description);
    setServicesText(detail.services.join("\n"));
    const confirmedIds = Object.values(detail.labels)
      .flat()
      .filter((label) => label.confirmed)
      .map((label) => label.id);
    setChecked(new Set(confirmedIds));
  }

  useEffect(() => {
    if (companyId) api.getCompany(companyId).then(applyCompany);
  }, [companyId]);

  if (!companyId) return null;

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const services = servicesText.split("\n").map((line) => line.trim()).filter(Boolean);
      const detail = await api.updateCompany(companyId!, name, description, services);
      applyCompany(detail);
    } finally {
      setSaving(false);
    }
  }

  async function handleConfirm(e: React.FormEvent) {
    e.preventDefault();
    setConfirming(true);
    try {
      const detail = await api.confirmLabels(companyId!, Array.from(checked));
      applyCompany(detail);
    } finally {
      setConfirming(false);
    }
  }

  function toggle(labelId: string) {
    setChecked((prev) => {
      const next = new Set(prev);
      if (next.has(labelId)) next.delete(labelId);
      else next.add(labelId);
      return next;
    });
  }

  if (!company) return <p className="loading-state">Loading…</p>;

  const hasLabels = LABEL_TYPES.some((type) => company.labels[type]?.length > 0);

  return (
    <>
      <h1>{company.name}</h1>
      <p className="page-sub">
        List the services the company sells, edit its description, and confirm which suggested sector, activity,
        capability, and keyword labels are correct.
      </p>

      <form onSubmit={handleSave}>
        <label htmlFor="name">Company name</label>
        <input id="name" type="text" value={name} onChange={(e) => setName(e.target.value)} required />

        <label htmlFor="description">Company description</label>
        <textarea
          id="description"
          rows={6}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          required
        />

        <label htmlFor="services">Services</label>
        <p id="services-hint" className="field-hint">
          One service per line, in the words a buyer would use, e.g. "Grounds maintenance" or "Building cleaning".
          Tenders are matched against each line separately. If this is empty, matching uses the description.
        </p>
        <textarea
          id="services"
          aria-describedby="services-hint"
          rows={6}
          value={servicesText}
          onChange={(e) => setServicesText(e.target.value)}
          placeholder={"Grounds maintenance\nBuilding cleaning\nIntegrated facilities management"}
        />

        <button type="submit" disabled={saving}>
          {saving ? "Saving…" : "Save & suggest labels"}
        </button>
      </form>

      {hasLabels && (
        <form onSubmit={handleConfirm}>
          <h2>Suggested labels</h2>
          <p>Tick the labels that are correct for this company. Unticked suggestions are discarded next time you save the description.</p>

          {LABEL_TYPES.map(
            (type) =>
              company.labels[type]?.length > 0 && (
                <fieldset key={type}>
                  <legend>{type[0].toUpperCase() + type.slice(1)}</legend>
                  {company.labels[type].map((label) => (
                    <label className="label-checkbox" key={label.id}>
                      <input
                        type="checkbox"
                        checked={checked.has(label.id)}
                        onChange={() => toggle(label.id)}
                      />
                      {label.value}
                      {!label.confirmed && <span className="tag-suggested"> suggested</span>}
                    </label>
                  ))}
                </fieldset>
              )
          )}

          <button type="submit" disabled={confirming}>
            {confirming ? "Confirming…" : "Confirm selected labels"}
          </button>
        </form>
      )}

      <Link className="btn" to={`/companies/${companyId}/recommendations`}>
        View matching tenders &rarr;
      </Link>
    </>
  );
}
