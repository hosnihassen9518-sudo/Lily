import React, { useEffect, useMemo, useState } from "react";
import { Download, Filter, RotateCw } from "lucide-react";
import { api } from "../services/api";
import { USB_BOARDS } from "../services/usbFlash";

const PAGE_SIZE = 50;
const fields = [
  ["affected_objects", "Affected objects"],
  ["action_type", "Type of action"],
  ["object_type", "Type of object"],
  ["username", "Username"],
  ["from_time", "From time", "datetime-local"],
  ["to_time", "To time", "datetime-local"],
  ["before", "Before"],
  ["after", "After"],
  ["description", "Description"],
  ["result", "Result"],
];

function queryFor(filters) {
  const params = new URLSearchParams();
  for (const [field, raw] of Object.entries(filters)) {
    const value = raw.trim();
    if (value) params.set(field, field.endsWith("_time") ? new Date(value).toISOString() : value);
  }
  return params;
}

function Snapshot({ value }) {
  if (value == null) return <span aria-label="No recorded value">—</span>;
  return <details className="audit-snapshot">
    <summary>View values</summary>
    <pre>{JSON.stringify(value, null, 2)}</pre>
  </details>;
}

export default function AuditPage() {
  const [draft, setDraft] = useState({});
  const [filters, setFilters] = useState({});
  const [anchors, setAnchors] = useState([null]);
  const [refresh, setRefresh] = useState(0);
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const query = useMemo(() => queryFor(filters), [filters]);
  const anchor = anchors.at(-1);
  const visible = rows.slice(0, PAGE_SIZE);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams(query);
    params.set("limit", String(PAGE_SIZE + 1));
    if (anchor) params.set("before_id", String(anchor));
    setLoading(true);
    setError("");
    api.auditEvents(params, controller.signal)
      .then(data => { if (!controller.signal.aborted) setRows(data); })
      .catch(error => {
        if (!controller.signal.aborted) {
          setRows([]);
          setError(error.message);
        }
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [query, anchor, refresh]);

  function apply(next) {
    setFilters(next);
    setAnchors([null]);
    setLoading(true);
    setRefresh(value => value + 1);
  }

  async function exportCsv() {
    setExporting(true);
    setError("");
    try {
      const response = await api.exportAudit(query);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = "lily-audit.csv";
      link.click();
      setTimeout(URL.revokeObjectURL.bind(URL, url), 1000);
    } catch (error) {
      setError(error.message);
    } finally {
      setExporting(false);
    }
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Audit log</h1>
          <p>Platform activity, sign-ins, and changes to records.</p>
        </div>
        <div className="access-actions">
          <button type="button" className="secondary-button" onClick={() => apply(filters)} disabled={loading}>
            <RotateCw size={16} aria-hidden="true" /> Refresh
          </button>
          <button type="button" className="primary-button" onClick={exportCsv} disabled={loading || exporting}>
            <Download size={16} aria-hidden="true" /> {exporting ? "Exporting…" : "Export CSV"}
          </button>
        </div>
      </div>
      <form className="panel form-grid audit-filters" aria-label="Audit filters" onSubmit={(event) => {
        event.preventDefault();
        apply({ ...draft });
      }}>
        <label>Event category
          <select value={draft.category ?? ""} onChange={(event) => setDraft({ ...draft, category: event.target.value })}>
            <option value="">All events</option>
            <option value="usb">USB flashes</option>
          </select>
        </label>
        {fields.map(([name, label, type]) => <label key={name}>{label}
          <input type={type ?? "search"} value={draft[name] ?? ""}
            onChange={(event) => setDraft({ ...draft, [name]: event.target.value })} />
        </label>)}
        <div className="audit-filter-actions">
          <button type="button" className="secondary-button" onClick={() => {
            setDraft({});
            apply({});
          }}>Clear filters</button>
          <button type="submit" className="primary-button">
            <Filter size={16} aria-hidden="true" /> Apply filters
          </button>
        </div>
      </form>
      {error && <div className="alert error" role="alert">{error}</div>}
      {loading ? <p role="status">Loading audit log…</p> : (
        <>
          <div className="panel table-wrap">
            <table className="audit-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Username</th>
                  <th>Type of action</th>
                  <th>Type of object</th>
                  <th>Affected objects</th>
                  <th>Before</th>
                  <th>After</th>
                  <th>Description</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((row) => {
                  const details = row.details;
                  const board = USB_BOARDS[details?.board_type]?.label ?? details?.board_type;
                  const program = details?.program_name ?? details?.program_key;
                  return <tr key={row.id}>
                    <td>{new Date(row.created_at).toLocaleString()}</td>
                    <td>{row.username}</td>
                    <td>{row.action_type}</td>
                    <td>{row.object_type}</td>
                    <td>
                      {row.affected_objects || "—"}
                      {board && <small className="audit-detail">{board}</small>}
                      {details?.board_mac && <small className="audit-detail mono">{details.board_mac}</small>}
                      {details?.serial_number && <small className="audit-detail">{details.serial_number}</small>}
                    </td>
                    <td><Snapshot value={row.before} /></td>
                    <td><Snapshot value={row.after ?? (program ? { program, revision: details.program_revision } : null)} /></td>
                    <td>{row.description}</td>
                    <td>{row.result}</td>
                  </tr>;
                })}
                {!visible.length && <tr><td colSpan={9} className="empty-row">No matching audit events.</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="audit-pages">
            <span>Page {anchors.length}</span>
            <button type="button" className="secondary-button" disabled={anchors.length === 1}
              onClick={() => setAnchors(anchors.slice(0, -1))}>Newer</button>
            <button type="button" className="secondary-button" disabled={rows.length <= PAGE_SIZE}
              onClick={() => setAnchors([...anchors, visible.at(-1).id])}>Older</button>
          </div>
        </>
      )}
    </>
  );
}
