import React, { useEffect, useState } from "react";
import { Code2, Download, Plus } from "lucide-react";
import Modal from "../components/Modal";
import { useAuth } from "../context/AuthContext";
import { api } from "../services/api";

const revNProfiles = ["lily_light", "lily_rgb_light", "lily_sound_light"];

function ProgramFeatures({ profile, expanded = false }) {
  if (!revNProfiles.includes(profile)) return null;
  const rgb = profile !== "lily_light";
  const music = profile === "lily_sound_light";
  return (
    <section className="rev-n-features" aria-label="Rev N features">
      <strong>Rev N · XIAO ESP32-C3</strong>
      <ul>
        <li>{rgb ? "RGB color" : "White light"}</li>
        <li>Brightness</li>
        {rgb && <li>Solid, breathe, rainbow</li>}
        <li>{music ? "Two touch buttons" : "Light touch button"}</li>
        {music && <li>Local MP3 and volume</li>}
        <li>Schedules</li>
        <li>Mobile app</li>
        <li>BLE setup</li>
        <li>Wi-Fi / MQTT</li>
      </ul>
      {expanded && <>
        <p>Tap to toggle power. Hold to dim in 10% steps.
          {rgb && " Double tap for the next color. Triple tap for the next animation."}</p>
        {music && <p>Tap the music button to play or stop the stored MP3. Tracks must fit in local storage. Streaming is unavailable.</p>}
        <p>Build and hardware verification pending. Use the Rev N XIAO ESP32-C3 with five addressable LEDs by default.</p>
      </>}
    </section>
  );
}

const emptyProgram = { key: "", name: "", description: "", profile: "", variables: {} };

export default function FirmwareProgramsPage() {
  const { can } = useAuth();
  const canPublish = can("firmware.publish");
  const [catalog, setCatalog] = useState(null);
  const [draft, setDraft] = useState(null);
  const [archive, setArchive] = useState(null);
  const [customName, setCustomName] = useState("");
  const [pageError, setPageError] = useState("");
  const [formError, setFormError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.firmwarePrograms().then(setCatalog).catch((error) => setPageError(error.message));
  }, []);

  const profile = catalog?.profiles.find((item) => item.key === draft?.profile);
  const variables = profile?.variables ?? [];
  const standardKeys = new Set(variables.map((item) => item.key));
  const customVariables = Object.entries(draft?.variables ?? {}).filter(([key]) => !standardKeys.has(key));

  function open(program = emptyProgram) {
    setDraft({ ...program, variables: { ...program.variables } });
    setArchive(null);
    setCustomName("");
    setFormError("");
  }

  function updateVariable(key, value) {
    setDraft((current) => ({ ...current, variables: { ...current.variables, [key]: value } }));
  }

  function removeVariable(key) {
    setDraft((current) => {
      const variables = { ...current.variables };
      delete variables[key];
      return { ...current, variables };
    });
  }

  function addVariable() {
    const key = customName.trim();
    if (!/^LILY_USER_[A-Z][A-Z0-9_]{0,47}$/.test(key) || key in draft.variables) {
      setFormError("Enter a unique uppercase variable name starting with LILY_USER_.");
      return;
    }
    setFormError("");
    updateVariable(key, "0");
    setCustomName("");
  }

  async function save(event) {
    event.preventDefault();
    if (!canPublish || busy) return;
    setBusy(true);
    setFormError("");
    try {
      const { key, name, description, profile, revision } = draft;
      const variables = Object.fromEntries(
        Object.entries(draft.variables)
          .filter(([, value]) => value !== "")
          .map(([key, value]) => [key, Number(value)]),
      );
      const saved = await api.saveFirmwareProgram({ key, name, description, profile, revision, variables }, archive);
      setCatalog((current) => ({
        ...current,
        programs: [...current.programs.filter((program) => program.key !== saved.key), saved]
          .sort((a, b) => a.name.localeCompare(b.name) || a.key.localeCompare(b.key)),
      }));
      setNotice(`${saved.name} revision ${saved.revision} saved. Products use it on their next flash.`);
      setDraft(null);
    } catch (error) {
      setFormError(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function download(program) {
    try {
      setFormError("");
      const response = await api.firmwareSource(program.key);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `${program.key}.zip`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setFormError(error.message);
    }
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Firmware Library</h1>
          <p>Manage ESP32 programs shared across products.</p>
        </div>
        {canPublish && <button className="primary-button" disabled={!catalog} onClick={() => open()}>
          <Plus size={18} /> Add program
        </button>}
      </div>
      {pageError && <div className="alert error" role="alert">{pageError}</div>}
      {notice && <div className="alert success" role="status">{notice}</div>}
      <div className="panel table-wrap">
        <table className="fixed-table firmware-table">
          <colgroup><col /><col /><col /><col className="revision-column" /><col className="firmware-actions-column" /></colgroup>
          <thead>
            <tr><th>Program</th><th>Build profile</th><th>Source</th><th>Revision</th><th>Actions</th></tr>
          </thead>
          <tbody>
            {catalog?.programs.map((program) => (
              <tr key={program.key}>
                <td><strong>{program.name}</strong><div className="muted-cell">{program.description}</div></td>
                <td>{catalog.profiles.find((item) => item.key === program.profile)?.name}
                  <ProgramFeatures profile={program.profile} />
                </td>
                <td>{program.source_files.length ? `ZIP · ${program.source_files.length} ${program.source_files.length === 1 ? "file" : "files"}` : "Bundled in Lily"}</td>
                <td>{program.revision}</td>
                <td><button className="secondary-button" onClick={() => open(program)} aria-label={`Open ${program.name}`}>
                  <Code2 size={16} /> {canPublish ? "Edit" : "View"}
                </button></td>
              </tr>
            ))}
            {!pageError && !catalog?.programs.length && <tr><td colSpan="5" className="empty-row">
              {catalog ? "No programs available." : "Loading programs…"}
            </td></tr>}
          </tbody>
        </table>
      </div>

      {draft && <Modal title={draft.revision ? draft.name : "Add firmware program"} wide onClose={() => !busy && setDraft(null)}>
        {formError && <div className="alert error" role="alert">{formError}</div>}
        <form className="form-grid" onSubmit={save}>
          <label>Program key
            <input required maxLength={80} pattern="[a-z0-9_\-]+" value={draft.key}
              disabled={!canPublish || busy || Boolean(draft.revision)}
              onChange={(event) => setDraft({ ...draft, key: event.target.value })} />
          </label>
          <label>Program name
            <input required maxLength={80} value={draft.name} disabled={!canPublish || busy}
              onChange={(event) => setDraft({ ...draft, name: event.target.value })} />
          </label>
          <label>Build profile
            <select required disabled={!canPublish || busy || Boolean(draft.revision)} value={draft.profile}
              onChange={(event) => setDraft({ ...draft, profile: event.target.value, variables: {} })}>
              <option value="">Choose build profile</option>
              {catalog.profiles.map((item) => <option key={item.key} value={item.key}>{item.name}</option>)}
            </select>
          </label>
          <label>Features and notes
            <textarea maxLength={500} value={draft.description} disabled={!canPublish || busy}
              onChange={(event) => setDraft({ ...draft, description: event.target.value })} />
          </label>
          <ProgramFeatures profile={draft.profile} expanded />
          <fieldset className="firmware-form-section" disabled={!canPublish || busy}>
            <legend>Source bundle</legend>
            {canPublish && <label>Upload ZIP
              <input type="file" accept=".zip,application/zip" onChange={(event) => setArchive(event.target.files[0] ?? null)} />
            </label>}
            {canPublish && <p>Up to 16 MiB. Put src/, include/ and any vendored libraries at the ZIP root. Builds use the selected Lily profile and factory configuration.</p>}
            {canPublish && draft.revision && (
              <button className="secondary-button" type="button" onClick={() => download(draft)}>
                <Download size={16} /> {draft.source_files.length ? "Download uploaded ZIP" : "Download bundled ZIP"}
              </button>
            )}
            {draft.source_files?.length > 0 && <details>
              <summary>{draft.source_files.length} uploaded files</summary>
              <ul className="firmware-source-files">{draft.source_files.map((file) => <li key={file}><code>{file}</code></li>)}</ul>
            </details>}
            {!draft.source_files?.length && <p>Uses the bundled Lily source when no ZIP is supplied.</p>}
          </fieldset>
          {profile && <fieldset className="firmware-form-section" disabled={!canPublish || busy}>
            <legend>Firmware variables</legend>
            <p>Changes apply on the next flash for every product using this program.</p>
            <div className="form-grid">
              {variables.map((variable) => (
                <label key={variable.key}>{variable.label}
                  <input type="number" step={1} min={variable.min} max={variable.max}
                    value={draft.variables[variable.key] ?? variable.default}
                    placeholder={String(variable.default)}
                    onChange={(event) => updateVariable(variable.key, event.target.value)} />
                </label>
              ))}
              {customVariables.map(([key, value]) => (
                <div key={key}>
                  <label>{key}
                    <input type="number" required step={1} min={-2147483648} max={2147483647}
                      value={value} onChange={(event) => updateVariable(key, event.target.value)} />
                  </label>
                  {canPublish && <button type="button" className="secondary-button" onClick={() => removeVariable(key)}>Remove {key}</button>}
                </div>
              ))}
              {canPublish && <div>
                <label>Custom variable name
                  <input value={customName} placeholder="LILY_USER_EXAMPLE" onChange={(event) => setCustomName(event.target.value)} />
                </label>
                <button type="button" className="secondary-button" disabled={!customName.trim()} onClick={addVariable}>Add variable</button>
              </div>}
            </div>
          </fieldset>}
          <div className="modal-actions firmware-form-section">
            <button type="button" className="secondary-button" disabled={busy} onClick={() => setDraft(null)}>Close</button>
            {canPublish && <button className="primary-button" disabled={busy}>Save program</button>}
          </div>
        </form>
      </Modal>}
    </>
  );
}
