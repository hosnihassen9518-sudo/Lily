import React, { lazy, Suspense, useEffect, useState } from "react";
import Modal from "./Modal";
import { api } from "../services/api";

const PrintDesignViewer = lazy(() => import("./PrintDesignViewer"));

function useObjectUrl(file) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    if (!file) {
      setUrl("");
      return;
    }
    const next = URL.createObjectURL(file);
    setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [file]);
  return url;
}

export default function PrintDesignDialog({ product, editable, onClose, onSaved }) {
  const { key, name, print_design_filename: filename } = product;
  const [storedStl, setStoredStl] = useState(null);
  const [storedImage, setStoredImage] = useState(null);
  const [stl, setStl] = useState(null);
  const [image, setImage] = useState(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(Boolean(filename));
  const [loadError, setLoadError] = useState("");
  const [saveError, setSaveError] = useState("");
  const stlUrl = useObjectUrl(storedStl);
  const imageUrl = useObjectUrl(image || storedImage);

  useEffect(() => {
    if (!filename) return;
    const controller = new AbortController();
    const { signal } = controller;
    Promise.allSettled([
      api.printDesignAsset(key, "stl", signal),
      api.printDesignAsset(key, "image", signal),
    ]).then(([design, photo]) => {
      if (signal.aborted) return;
      if (design.status === "fulfilled") setStoredStl(design.value);
      if (photo.status === "fulfilled") setStoredImage(photo.value);
      if (design.status === "rejected" || photo.status === "rejected") {
        setLoadError("Some saved files could not be loaded.");
      }
      setLoading(false);
    });
    return () => controller.abort();
  }, [key, filename]);

  async function save(event) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setSaveError("");
    try {
      const saved = await api.savePrintDesign(key, stl, image);
      onSaved(key, saved.print_design_filename);
    } catch (error) {
      setSaveError(error.message);
    } finally {
      setBusy(false);
    }
  }

  const preview = stl || storedStl;
  return (
    <Modal title={`3D print design · ${name}`} wide onClose={() => !busy && onClose()}>
      <div className="print-design-dialog">
        {loading && <p role="status">Loading saved files…</p>}
        {loadError && <p className="alert error" role="alert">{loadError}</p>}
        <div className="print-design-preview">
          <section aria-label="Model preview">
            {preview ? (
              <Suspense fallback={<p role="status">Loading 3D viewer…</p>}>
                <PrintDesignViewer file={preview} />
              </Suspense>
            ) : <div className="print-design-stage"><p>{loading ? "Loading STL…" : "No STL to preview."}</p></div>}
            {stlUrl && <a className="secondary-button print-design-download" href={stlUrl} download={filename}>Download saved STL</a>}
          </section>
          <section aria-label="Product image">
            {imageUrl
              ? <img className="print-design-photo" src={imageUrl} alt={`${name} product image`} />
              : <div className="print-design-stage"><p>{loading ? "Loading image…" : "No product image."}</p></div>}
          </section>
        </div>
        {editable && <form className="form-grid print-design-form" onSubmit={save}>
          <label>
            {filename ? "Replace STL file" : "STL file"}
            <input type="file" accept=".stl" required={!filename} disabled={busy}
              onChange={(event) => setStl(event.target.files[0] || null)} />
            <small>Up to 8 MB and 120,000 triangles</small>
          </label>
          <label>
            {filename ? "Replace product image" : "Product image"}
            <input type="file" accept="image/jpeg,image/png,image/webp" required={!filename} disabled={busy}
              onChange={(event) => setImage(event.target.files[0] || null)} />
            <small>JPEG, PNG or WebP up to 5 MB</small>
          </label>
          {saveError && <p role="alert" className="alert error">{saveError}</p>}
          <div>
            <button type="submit" className="primary-button" disabled={busy || (!stl && !image)}>
              {busy ? "Saving…" : "Save print design"}
            </button>
          </div>
        </form>}
      </div>
    </Modal>
  );
}
