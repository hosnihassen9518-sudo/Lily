import React, { useEffect, useId, useRef, useState } from "react";

export default function UsbFlashLog({ entries }) {
  const id = useId();
  const viewer = useRef(null);
  const [copyStatus, setCopyStatus] = useState("");
  const text = entries.join("\n");

  useEffect(() => {
    const panel = viewer.current;
    if (panel && document.activeElement !== panel) panel.scrollTop = panel.scrollHeight;
  }, [text]);

  async function copyLog() {
    try {
      await navigator.clipboard.writeText(text);
      setCopyStatus("Log copied.");
    } catch {
      viewer.current?.select();
      setCopyStatus("Log selected. Use your keyboard to copy it.");
    }
  }

  return (
    <div className="usb-flash-log">
      <div className="usb-flash-log-header">
        <label htmlFor={id}>Flash log</label>
        <button type="button" className="secondary-button" disabled={!entries.length} onClick={copyLog}>Copy log</button>
      </div>
      <textarea id={id} ref={viewer} value={text} readOnly rows={7}
        spellCheck={false} placeholder="USB and server build messages will appear here." />
      {copyStatus && <p role="status">{copyStatus}</p>}
    </div>
  );
}
