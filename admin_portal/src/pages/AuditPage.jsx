import React, { useEffect, useState } from "react";
import { api } from "../services/api";
import { USB_BOARDS } from "../services/usbFlash";
export default function AuditPage() {
  const [rows, setRows] = useState([]),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(true);
  const [category, setCategory] = useState("");
  const usbOnly = category === "usb";
  async function load() {
    setLoading(true);
    setError("");
    try {
      setRows(await api.access(usbOnly ? "/access/audit?category=usb" : "/access/audit"));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    load();
  }, [category]);
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Audit log</h1>
          <p>Administrative changes and access events. Secrets are excluded.</p>
        </div>
        <div className="access-actions">
          <label className="audit-filter">Event type
            <select value={category} onChange={(event) => setCategory(event.target.value)}>
              <option value="">All events</option>
              <option value="usb">USB flashes</option>
            </select>
          </label>
          <button type="button" className="secondary-button" onClick={load}>Refresh</button>
        </div>
      </div>
      {error && (
        <div className="alert error" role="alert">
          {error}
        </div>
      )}
      {loading ? (
        <p>Loading audit log…</p>
      ) : (
        <div className="panel table-wrap">
          <table className={usbOnly ? "usb-audit-table" : undefined}>
            <thead>
              <tr>
                <th>When</th>
                <th>Actor</th>
                <th>Action</th>
                {usbOnly ? <><th>Board</th><th>MAC address</th><th>Program</th></> : <th>Target</th>}
                <th>Result</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>{new Date(r.created_at).toLocaleString()}</td>
                  <td>{r.actor_email ?? r.actor_id ?? "System"}</td>
                  <td>{usbOnly ? ({
                    "inventory.usb_flash.blank": r.details?.erase_flash ? "Erase and install" : "Factory install",
                    "inventory.usb_flash.keep": "Deploy",
                    "inventory.usb_flash.reset": "Reset and deploy",
                    "inventory.usb_flash.replace": "Erase and replace",
                  }[r.action] ?? r.action) : r.action}</td>
                  {usbOnly ? <>
                    <td>{USB_BOARDS[r.details?.board_type]?.label ?? r.details?.board_type ?? "Unknown"}
                      {r.details?.serial_number && <small className="audit-detail">{r.details.serial_number}</small>}</td>
                    <td className="mono">{r.details?.board_mac ?? "—"}</td>
                    <td>{r.details?.program_name ?? r.details?.program_key ?? "Unknown"}
                      {r.details?.program_revision != null && <small className="audit-detail">Revision {r.details.program_revision}</small>}</td>
                  </> : <td>{r.target || "—"}</td>}
                  <td>{r.result}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!rows.length && <p className="access-panel">No audit events yet.</p>}
        </div>
      )}
    </>
  );
}
