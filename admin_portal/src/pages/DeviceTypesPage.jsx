import { useAuth } from "../context/AuthContext";
import UsbFlashDialog from "../components/UsbFlashDialog";
import Modal from "../components/Modal";
import PermissionGate from "../components/PermissionGate";
import PrintDesignDialog from "../components/PrintDesignDialog";
import React, { useEffect, useState } from "react";
import { api } from "../services/api";

export default function DeviceTypesPage() {
  const { can } = useAuth();
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [caps, setCaps] = useState("");
  const [models, setModels] = useState([]);
  const [features, setFeatures] = useState([]);
  const [programs, setPrograms] = useState([]);
  const [flash, setFlash] = useState(null);
  const [printProduct, setPrintProduct] = useState(null);
  const canReadProducts = can("models.read");
  const canFlash = can("inventory.change") && can("inventory.export_secrets");
  const emptyModel = {
    key: "",
    name: "",
    device_type_id: "",
    hardware_version: "1.0",
    firmware_program_key: "",
    theme_key: "",
    image_key: "",
    capabilities: [],
  };
  const [model, setModel] = useState(emptyModel);
  const [showModel, setShowModel] = useState(false);
  const [showType, setShowType] = useState(false);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);

  async function load() {
    try {
      setError("");
      const [types, models, features, firmware] = await Promise.all([
        can("device_types.read") ? api.deviceTypes() : Promise.resolve([]),
        api.deviceModels(),
        api.deviceFeatures(),
        api.firmwarePrograms(),
      ]);
      setRows(types);
      setModels(models);
      setFeatures(features);
      setPrograms(firmware.programs);
      setReady(true);
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    if (canReadProducts) load();
  }, [canReadProducts]);

  function toggleFeature(key, checked) {
    setModel((current) => {
      const selected = new Set(current.capabilities);
      if (checked) {
        selected.add(key);
        if (["brightness", "rgb"].includes(key)) {
          selected.add("light");
          selected.add("power");
        }
        if (key === "light") selected.add("power");
        if (key === "volume") selected.add("audio");
      } else {
        selected.delete(key);
        if (key === "power") {
          selected.delete("light");
          selected.delete("brightness");
          selected.delete("rgb");
        }
        if (key === "light") {
          selected.delete("brightness");
          selected.delete("rgb");
        }
        if (key === "audio") selected.delete("volume");
      }
      return {
        ...current,
        capabilities: features.map((f) => f.key).filter((k) => selected.has(k)),
      };
    });
  }
  async function saveModel(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const { key, firmware_target, print_design_filename, ...fields } = model;
      const payload = {
        ...fields,
        device_type_id: Number(model.device_type_id),
        firmware_program_key: model.firmware_program_key || null,
        theme_key: model.theme_key || null,
        image_key: model.image_key || null,
      };
      const response = editing
        ? await api.updateDeviceModel(key, payload)
        : await api.createDeviceModel({ key, ...payload });
      setModel(emptyModel);
      setEditing(false);
      setShowModel(false);
      await load();
      if (response?.schedule_sync_pending?.length)
        setNotice(
          "Model saved. Schedule updates are waiting for the server or devices to reconnect.",
        );
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function deleteModel() {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api.deleteDeviceModel(deleting.key);
      if (model.key === deleting.key) {
        setModel(emptyModel);
        setEditing(false);
      }
      setDeleting(null);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function create(e) {
    e.preventDefault();
    try {
      await api.createDeviceType({
        key,
        name,
        capabilities: caps
          .split(",")
          .map((v) => v.trim())
          .filter(Boolean),
      });
      setKey("");
      setName("");
      setCaps("");
      setShowType(false);
      await load();
    } catch (e) {
      setError(e.message);
    }
  }

  const selectedType = rows.find((type) => type.id === Number(model.device_type_id));
  const typeTarget = { lily_audio_light: "esp32_device", test_light: "esp32_test_light" }[selectedType?.key];
  const compatiblePrograms = programs.filter((program) => !typeTarget || program.firmware_target === typeTarget);

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Products</h1>
          <p>Manage product models, firmware, mobile controls, and 3D print designs.</p>
          </div><div className="access-actions">
            {canFlash && can("inventory.create") && <button className="secondary-button" onClick={() => setFlash({ factoryOnly: true })}>Add USB device</button>}
            {canFlash && <button className="secondary-button" onClick={() => setFlash({})}>Flash device over USB</button>}
            {canReadProducts && can("models.create") && <button className="primary-button" onClick={()=>{setModel(emptyModel);setEditing(false);setShowModel(true);setError("");}}>Create product</button>}
            {canReadProducts && can("device_types.create") && <button className="secondary-button" onClick={()=>setShowType(true)}>Create device type</button>}
        </div>
      </div>
      {error && !showModel && !showType && (
        <div className="alert error" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="alert" role="status">
          {notice}
        </div>
      )}
      {showModel && <Modal title={editing ? "Edit product" : "Create product"} wide onClose={()=>!busy && setShowModel(false)}>
      {error && <div role="alert" className="alert error">{error}</div>}
      <div>
        <div className="panel-header">
          <div>
            <h3>Model details</h3>
            <p>Model keys identify factory devices and cannot be changed.</p>
          </div>
        </div>
        <form
          onSubmit={saveModel}
          className="form-grid"
          style={{ padding: 20 }}
        >
          <label>
            Model key
            <input
              required
              maxLength={80}
              disabled={editing || busy}
              value={model.key}
              onChange={(e) => setModel({ ...model, key: e.target.value })}
            />
          </label>
          <label>
            Model name
            <input
              required
              maxLength={80}
              disabled={busy}
              value={model.name}
              onChange={(e) => setModel({ ...model, name: e.target.value })}
            />
          </label>
          <label>
            Device type
            <select
              required
              disabled={busy}
              value={model.device_type_id}
              onChange={(e) => setModel({
                ...model, device_type_id: e.target.value, firmware_program_key: "",
              })}
            >
              <option value="">Choose type</option>
              {rows.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Hardware version
            <input
              required
              disabled={busy}
              value={model.hardware_version}
              onChange={(e) =>
                setModel({ ...model, hardware_version: e.target.value })
              }
            />
          </label>
          <label>
            Firmware program
            <select
              required={!editing || Boolean(models.find((product) => product.key === model.key)?.firmware_program_key)}
              disabled={busy}
              value={model.firmware_program_key ?? ""}
              onChange={(e) => setModel({ ...model, firmware_program_key: e.target.value })}
            >
              <option value="">Choose a program</option>
              {compatiblePrograms.map((program) => (
                <option key={program.key} value={program.key}>{program.name} ({program.key})</option>
              ))}
            </select>
          </label>
          <label>
            Mobile theme
            <select disabled={busy} value={model.theme_key ?? ""}
              onChange={(e) => setModel({ ...model, theme_key: e.target.value })}>
              <option value="">Default</option>
              <option value="kids">Kids</option>
              <option value="gaming">Gaming</option>
            </select>
          </label>
          <label>
            Device picture
            <select disabled={busy} value={model.image_key ?? ""}
              onChange={(e) => setModel({ ...model, image_key: e.target.value })}>
              <option value="">Automatic</option>
              <option value="lily-light">Lily Light</option>
              <option value="lily-speaker">Lily Light + Speaker</option>
              <option value="gaming-light">Gaming light</option>
              <option value="gaming-speaker">Gaming light + speaker</option>
            </select>
          </label>
          <fieldset style={{ gridColumn: "1 / -1" }} disabled={busy || !ready || !can(editing ? "models.change" : "models.create")}>
            <legend>Supported features</legend>
            <p>
              Light requires Power. Brightness and RGB require Light. Volume
              requires Audio. Selecting these features also selects their
              prerequisite. Removing a prerequisite removes its dependent
              features. No selection enables no controls.
            </p>
            <div className="model-features">
              {features.map((f) => (
                <label key={f.key}>
                  <input
                    type="checkbox"
                    aria-label={f.name}
                    checked={model.capabilities.includes(f.key)}
                    onChange={(e) => toggleFeature(f.key, e.target.checked)}
                  />
                  <span>
                    <strong>{f.name}</strong>
                    <small>{f.description}</small>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <div>
            <button
              className="primary-button"
              disabled={busy || !ready || !can(editing ? "models.change" : "models.create")}
              type="submit"
            >
              {busy ? "Saving…" : editing ? "Save model" : "Save new model"}
            </button>
            {(
              <button
                className="secondary-button"
                disabled={busy}
                type="button"
                onClick={() => {
                  setModel(emptyModel);
                  setEditing(false);
                  setShowModel(false);
                }}
              >
                Cancel
              </button>
            )}
          </div>
        </form>
      </div>
      </Modal>}
      {deleting && (
        <div
          className="panel"
          style={{ padding: 20, marginBottom: 20 }}
          role="alertdialog"
          aria-label="Delete model"
        >
          <p>
            Delete {deleting.name}? Models used by devices cannot be deleted.
          </p>
          <PermissionGate permission="models.delete" action>
            <button
              className="danger-button"
              disabled={busy}
              onClick={deleteModel}
            >
              Confirm delete
            </button>
          </PermissionGate>
          <button
            className="secondary-button"
            disabled={busy}
            onClick={() => setDeleting(null)}
          >
            Cancel deletion
          </button>
        </div>
      )}
      {canReadProducts && <div className="panel" style={{ marginBottom: 20 }}>
        <div className="table-wrap">
          <table className="fixed-table products-table">
            <colgroup><col /><col /><col /><col /><col className="product-print-column" /><col className="product-actions-column" /></colgroup>
            <thead>
              <tr>
                <th>Model</th>
                <th>Type</th>
                <th>Hardware / firmware</th>
                <th>Features</th>
                <th>3D print design</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {models.map((m) => (
                <tr key={m.key}>
                  <td>
                    <strong>{m.name}</strong>
                    <div className="mono">{m.key}</div>
                  </td>
                  <td>
                    {rows.find((t) => t.id === m.device_type_id)?.name ||
                      m.device_type_id}
                  </td>
                  <td>
                    {m.hardware_version}
                    <div>{programs.find((program) => program.key === m.firmware_program_key)?.name ?? "No program assigned"}</div>
                  </td>
                  <td>{m.capabilities?.join(", ") || "No controls"}</td>
                  <td>
                    {(m.print_design_filename || can("models.change")) ? (
                      <button type="button" className="secondary-button"
                        aria-label={`${m.print_design_filename ? "View" : "Attach"} 3D print design for ${m.name}`}
                        onClick={() => setPrintProduct(m)}>
                        {m.print_design_filename ? "View design" : "Attach design"}
                      </button>
                    ) : "—"}
                  </td>
                  <td>
                    <div className="product-row-actions">
                      <div>{canFlash && m.firmware_program_key && (
                        <button className="secondary-button" onClick={() => setFlash({ product: {
                          ...m, firmware_profile: programs.find((program) => program.key === m.firmware_program_key)?.profile,
                        } })}
                          aria-label={`Flash ${m.name} over USB`}>
                          Flash over USB
                        </button>
                      )}</div>
                      <PermissionGate permission="models.change" action>
                        <button
                          disabled={busy}
                          className="secondary-button"
                          aria-label={`Edit ${m.name}`}
                          onClick={() => {
                            setModel({
                              ...m,
                              capabilities: [...(m.capabilities || [])],
                            });
                            setEditing(true);
                            setShowModel(true);
                            setError("");
                          }}
                        >
                          Edit
                        </button>
                      </PermissionGate>
                      <PermissionGate permission="models.delete" action>
                        <button
                          disabled={busy}
                          className="secondary-button danger-text"
                          aria-label={`Delete ${m.name}`}
                          onClick={() => setDeleting(m)}
                        >
                          Delete
                        </button>
                      </PermissionGate>
                    </div>
                  </td>
                </tr>
              ))}
              {!models.length && (
                <tr>
                  <td colSpan="6" className="empty-row">
                    {ready ? "No device models." : "Loading models…"}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>}
      {printProduct && <PrintDesignDialog
        product={printProduct}
        editable={can("models.change")}
        onClose={() => setPrintProduct(null)}
        onSaved={(key, filename) => {
          setModels((current) => current.map((item) =>
            item.key === key ? { ...item, print_design_filename: filename } : item));
          setPrintProduct(null);
          setNotice("3D print design saved.");
        }}
      />}
      {flash && <UsbFlashDialog guided
        {...flash}
        allowFactory={can("inventory.create")}
        allowReset={can("devices.delete")}
        onClose={() => setFlash(null)}
      />}
      {showType && <Modal title="Create device type" onClose={()=>setShowType(false)}>
      {error && <div role="alert" className="alert error">{error}</div>}
      <div className="panel" style={{ marginBottom: 20 }}>
        <div className="panel-header">
          <div>
            <h2>Add device type</h2>
            <p>
              Capabilities are comma separated, for example power, brightness,
              rgb.
            </p>
          </div>
        </div>
        <form onSubmit={create} className="form-grid" style={{ padding: 20 }}>
          <label>
            Key
            <input
              value={key}
              onChange={(e) => setKey(e.target.value)}
              placeholder="smart_light"
              required
            />
          </label>
          <label>
            Name
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Smart Light"
              required
            />
          </label>
          <label style={{ gridColumn: "1 / -1" }}>
            Capabilities
            <input
              value={caps}
              onChange={(e) => setCaps(e.target.value)}
              placeholder="power, brightness, rgb"
            />
          </label>
          <div>
            <PermissionGate permission="device_types.create" action>
              <button className="primary-button" type="submit">
                Create type
              </button>
            </PermissionGate>
          </div>
        </form>
      </div>
      </Modal>}
      <div className="panel">
        <div className="table-wrap">
          <table className="fixed-table types-table">
            <colgroup><col /><col /><col /></colgroup>
            <thead>
              <tr>
                <th>Name</th>
                <th>Key</th>
                <th>Capabilities</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.id}>
                  <td>
                    <strong>{t.name}</strong>
                  </td>
                  <td className="mono">{t.key}</td>
                  <td>{t.capabilities.join(", ") || "—"}</td>
                </tr>
              ))}
              {!rows.length && (
                <tr>
                  <td colSpan="3" className="empty-row">
                    No device types.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
