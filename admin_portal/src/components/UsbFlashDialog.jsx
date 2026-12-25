import React, { useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import { FactoryResumeConflict, USB_BOARDS, closeBoard, connectBoard, eraseFactoryFlash, factoryImageMatches, requireReplaceableFlash, validatePackage, verifyBoot, verifyResume, writeFirmware } from "../services/usbFlash";
import Modal from "./Modal";
import UsbFlashLog from "./UsbFlashLog";

export default function UsbFlashDialog({ allowFactory, allowReset, factoryOnly = false, product, onClose, onComplete }) {
  const remoteHttp = window.location.protocol === "http:"
    && !["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
  const checkCatalogBeforeConnect = factoryOnly || remoteHttp;
  const session = useRef(null);
  const mounted = useRef(true);
  const running = useRef(false);
  const [board, setBoard] = useState(null);
  const [detectedBoard, setDetectedBoard] = useState(null);
  const [device, setDevice] = useState(null);
  const [recovery, setRecovery] = useState(null);
  const [models, setModels] = useState([]);
  const [modelKey, setModelKey] = useState(product?.key ?? "");
  const [loadingModels, setLoadingModels] = useState(checkCatalogBeforeConnect);
  const [modelLoadError, setModelLoadError] = useState("");
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const [mode, setMode] = useState("keep");
  const [resetTarget, setResetTarget] = useState(null);
  const [resetReady, setResetReady] = useState(false);
  const [resetConfirmed, setResetConfirmed] = useState(false);
  const [eraseConfirmed, setEraseConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState("");
  const [log, setLog] = useState([]);
  const lastProgress = useRef("");
  const [error, setError] = useState("");
  const [completion, setCompletion] = useState(null);
  const [finished, setFinished] = useState(false);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (!running.current) void disconnect().catch(() => {});
    };
  }, []);

  useEffect(() => {
    if (!checkCatalogBeforeConnect) return;
    let current = true;
    api.usbFlashModels()
      .then(available => { if (current) setModels(available); })
      .catch(err => { if (current) setModelLoadError(err.message || "Could not check USB flashing availability."); })
      .finally(() => { if (current) setLoadingModels(false); });
    return () => { current = false; };
  }, [checkCatalogBeforeConnect, catalogAttempt]);

  const shownBoard = board ?? detectedBoard;
  const supported = board && board.kind !== "unsupported";
  const canReplace = board?.kind === "unknown" && allowFactory &&
    (device?.status === "available" || device?.replace_flash === true);
  const showFactoryAction = supported && allowFactory && (
    board.kind === "blank" || (board.kind === "unknown" && (canReplace || device?.factory_pending))
  );
  const canPush = showFactoryAction && !!modelKey && (!canReplace || eraseConfirmed)
    && (!device?.model_key || device.model_key === modelKey);
  const factoryAction = device?.factory_pending
    ? factoryOnly ? "Resume configuration push" : "Resume factory flash"
    : canReplace ? "Erase and install Lily" : factoryOnly ? "Push configuration" : "Flash firmware";

  async function disconnect() {
    const current = session.current;
    session.current = null;
    await closeBoard(current);
  }

  function appendLog(message, source = "USB", timestamp = Date.now()) {
    const time = new Date(timestamp).toLocaleTimeString();
    setLog((entries) => [...entries, `[${time}] [${source}] ${message}`].slice(-180));
  }

  function reportProgress(message) {
    setProgress(message);
    const milestone = message.replace(/· (\d+)%$/, (_, percent) => `· ${Math.floor(Number(percent) / 25) * 25}%`);
    if (milestone !== lastProgress.current) {
      appendLog(milestone);
      lastProgress.current = milestone;
    }
  }

  async function preparePackage(payload) {
    const id = globalThis.crypto?.randomUUID?.();
    if (!id) return api.usbFlashPackage(payload);
    let after = 0;
    let timer;
    const pending = new AbortController();
    async function readLog(signal) {
      const result = await api.usbFlashBuildLog(id, after, signal);
      if (signal.aborted) return;
      for (const entry of result.entries) {
        appendLog(entry.message, "Server", entry.timestamp);
        after = entry.index;
      }
    }
    async function poll() {
      try {
        await readLog(pending.signal);
      } catch {
        // Diagnostic polling never interrupts a firmware request.
      }
      if (!pending.signal.aborted) timer = setTimeout(poll, 3000);
    }
    timer = setTimeout(poll, 1000);
    try {
      return await api.usbFlashPackage({ ...payload, diagnostic_id: id });
    } finally {
      clearTimeout(timer);
      pending.abort();
      const final = new AbortController();
      const deadline = setTimeout(() => final.abort(), 2000);
      try {
        await readLog(final.signal);
      } catch {
        appendLog("Server build diagnostics could not be retrieved.", "Server");
      } finally {
        clearTimeout(deadline);
      }
    }
  }

  async function perform(action) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError("");
    lastProgress.current = "";
    try {
      await action();
    } catch (err) {
      const message = err.name === "NotFoundError" ? "No USB port selected." : err.message || "USB operation failed.";
      setError(message);
      appendLog(message, "Error");
    } finally {
      if (!mounted.current) await disconnect().catch(() => {});
      running.current = false;
      setBusy(false);
      setProgress("");
    }
  }

  function disconnectDetectedBoard() {
    return perform(async () => {
      await disconnect();
      setBoard(null);
      setDetectedBoard(null);
      setDevice(null);
      setRecovery(null);
      appendLog("USB board disconnected.");
    });
  }

  function connect() {
    if (loadingModels || modelLoadError) return;
    return perform(async () => {
      setDetectedBoard(null);
      setEraseConfirmed(false);
      const next = await connectBoard(reportProgress);
      session.current = next;
      try {
        let detected = next.board;
        setDetectedBoard(detected);
        const size = detected.flash_size ? `${detected.flash_size / (1024 * 1024)} MiB flash` : "flash size unavailable";
        appendLog(`Detected ${detected.chip}, ${size}. ${detected.reason ?? `Flash state: ${detected.kind}.`}`);
        if (detected.kind === "unsupported") {
          setBoard(detected);
          return;
        }
        const pending = detected.partition_sha256 ? await api.usbFlashRecovery(detected.mac) : null;
        if (pending) {
          if ((pending.board_type && pending.board_type !== detected.board_type) || pending.partition_sha256 !== detected.partition_sha256 ||
              (detected.serial_number && pending.serial_number !== detected.serial_number)) {
            throw new Error("The board does not match the saved USB update.");
          }
          detected = { ...detected, kind: "existing", serial_number: pending.serial_number };
        }
        if (resetTarget && (detected.mac !== resetTarget.mac || detected.serial_number !== resetTarget.serial_number)) {
          throw new Error("Reconnect the same Lily board to continue the reset update.");
        }
        let known = pending;
        if (!known && detected.kind === "existing") {
          known = await api.usbFlashDevice(detected.serial_number, detected.mac);
        } else if (!known && detected.kind === "unknown" && allowFactory) {
          known = await api.usbFlashFactoryStatus(detected.mac);
          if (known.board_type && known.board_type !== detected.board_type) {
            throw new Error("The saved factory package is for a different board type.");
          }
        }
        if (product && known && (detected.kind === "existing" || known.model_key) && known.model_key !== product.key) {
          throw new Error(known.model_key
            ? `This board belongs to ${known.name}. Open that product to flash it.`
            : "This board has no product assigned in inventory.");
        }
        const available = allowFactory && !checkCatalogBeforeConnect && !product ? await api.usbFlashModels() : null;
        setDevice(known);
        setRecovery(pending);
        if (available) setModels(available);
        if (!factoryOnly && !product) setModelKey(known?.model_key ?? "");
        setBoard(known?.factory_pending ? { ...detected, kind: "unknown" } : detected);
      } catch (err) {
        await disconnect().catch(() => {});
        throw err;
      }
    });
  }

  async function checkReset(target) {
    reportProgress("Waiting for Lily to finish its factory reset…");
    const result = await api.usbFlashReset(target);
    if (result.status === "completed") setResetReady(true);
    else if (result.status !== "pending") throw new Error("Lily did not confirm the reset.");
  }

  function requestReset() {
    return perform(async () => {
      const target = { mac: board.mac, serial_number: board.serial_number };
      await disconnect();
      setBoard(null);
      setResetTarget(target);
      await checkReset(target);
    });
  }

  async function finish(payload) {
    reportProgress("Saving the verified flash result…");
    const result = await api.usbFlashComplete(payload);
    if (result.status !== "completed") throw new Error("The inventory update was not confirmed. Save the verified result again.");
    appendLog("Flash and reboot verified. Inventory updated.");
    setFinished(true);
    onComplete?.(payload.serial_number);
  }

  function flash() {
    return perform(async () => {
      const current = session.current;
      if (board?.kind !== "existing" && !canPush) return;
      if (!current || !supported || !modelKey || (board.kind !== "existing" && !allowFactory)) throw new Error("Connect an authorized board and choose its model.");
      const existing = board.kind === "existing";
      const selectedMode = recovery?.mode ?? (resetReady ? "reset" : existing ? "keep" : "blank");
      const { chip, mac, flash_size, serial_number, partition_sha256, board_type } = board;
      const payload = { mode: selectedMode, board_type, chip, mac, flash_size, model_key: modelKey };
      if (selectedMode !== "blank") Object.assign(payload, { serial_number, partition_sha256 });
      if (board.kind === "unknown" && !device?.factory_pending) payload.replace_flash = true;
      if ((board.kind === "unknown" && device?.factory_pending) || recovery) payload.resume = true;
      let writing = false;
      let written = false;
      let verifying = false;
      try {
        if (payload.replace_flash) {
          reportProgress("Checking for existing Lily firmware…");
          await requireReplaceableFlash(current);
        }
        reportProgress("Preparing firmware for this board…");
        const pkg = await preparePackage(payload);
        if (typeof pkg.completion_token !== "string" || !pkg.completion_token) throw new Error("The firmware package has no completion token.");
        if (!mounted.current) return;
        const profile = device?.firmware_profile ?? product?.firmware_profile
          ?? models.find((model) => model.key === modelKey)?.firmware_profile;
        reportProgress("Validating the firmware package for the connected board…");
        const files = await validatePackage(pkg, board, selectedMode, modelKey, profile);
        if (payload.replace_flash && !pkg.replace_flash) {
          throw new Error("The prepared package does not authorize flash replacement. Reconnect before trying again.");
        }
        let eraseFirst = Boolean(payload.replace_flash);
        let alreadyWritten = false;
        if (payload.resume && selectedMode === "blank") {
          reportProgress("Checking the previous factory write…");
          try {
            await verifyResume(current.loader, flash_size, files);
          } catch (err) {
            // An earlier successful boot may have initialized NVS or the file
            // system. In that case verify the installed image without writing.
            if (device?.factory_pending && board.serial_number === pkg.serial_number &&
                await factoryImageMatches(current.loader, files)) {
              alreadyWritten = true;
              reportProgress("Checking the previously written firmware at reboot…");
              verifying = true;
              await verifyBoot(current, pkg.serial_number);
            } else if (err instanceof FactoryResumeConflict && pkg.replace_flash && canReplace && eraseConfirmed) {
              reportProgress("Checking for existing Lily firmware…");
              await requireReplaceableFlash(current);
              eraseFirst = true;
            } else {
              throw err;
            }
          }
        }
        if (!mounted.current) return;
        if (!alreadyWritten) {
          writing = true;
          if (eraseFirst) {
            reportProgress("Erasing and checking the board’s flash…");
            await eraseFactoryFlash(current);
          }
          await writeFirmware(current, files, reportProgress);
          written = true;
          reportProgress("Flash verified. Checking Lily’s boot identity…");
          await verifyBoot(current, pkg.serial_number);
        }
        const result = { mode: selectedMode, serial_number: pkg.serial_number, mac, completion_token: pkg.completion_token };
        setCompletion(result);
        await finish(result);
      } catch (err) {
        if (writing && !written) throw new Error(`${err.message || "Flash did not finish."} Reconnect the same board and retry its prepared firmware.`);
        throw err;
      } finally {
        if (writing || verifying) {
          await disconnect().catch(() => {});
          setBoard(null);
        }
      }
    });
  }

  async function dismiss() {
    if (running.current) return;
    await perform(async () => {
      await disconnect();
      onClose();
    });
  }

  return (
    <Modal title={product ? `Flash ${product.name} over USB` : factoryOnly ? "Add device" : "Flash Lily over USB"} onClose={dismiss}>
      <div className="form-grid" aria-busy={busy}>
        {factoryOnly && !completion && (
          <>
            <label>
              Lily model
              <select value={modelKey} onChange={event => setModelKey(event.target.value)}
                disabled={busy || board?.kind === "existing" || loadingModels}>
                <option value="">{loadingModels ? "Loading models…" : "Select model"}</option>
                {models.map(model => <option key={model.key} value={model.key}>{model.name}</option>)}
              </select>
            </label>
            {!loadingModels && !modelLoadError && !models.length && <p>No Lily models are available for USB setup.</p>}
          </>
        )}
        {modelLoadError && (
          <div className="alert error" role="alert">
            <p>{modelLoadError}</p>
            <button type="button" className="secondary-button" onClick={() => {
              setModelLoadError("");
              setLoadingModels(true);
              setCatalogAttempt(attempt => attempt + 1);
            }}>{factoryOnly ? "Retry loading models" : "Check again"}</button>
          </div>
        )}
        {!factoryOnly && loadingModels && <p role="status">Checking USB flashing availability…</p>}
        {!shownBoard && !resetTarget && !completion && (
          <p>Connect the board with a USB data cable and select its serial port. Lily will detect the chip and check support.</p>
        )}
        {shownBoard && (
          <dl className="usb-device-details" aria-label="Detected board">
            <dt>Chip</dt><dd>{shownBoard.chip}</dd>
            <dt>Flash</dt><dd>{shownBoard.flash_size ? `${shownBoard.flash_size / (1024 * 1024)} MiB` : "Unavailable"}</dd>
            <dt>Support</dt><dd>{shownBoard.kind === "unsupported" ? "Unsupported" : "Supported"}</dd>
            {shownBoard.kind === "unsupported" ? <><dt>Reason</dt><dd>{shownBoard.reason}</dd></> : <>
              <dt>Compatible profile</dt><dd>{USB_BOARDS[shownBoard.board_type]?.label ?? shownBoard.chip}</dd>
              <dt>Board MAC</dt><dd className="mono">{shownBoard.mac}</dd>
              <dt>Serial number</dt><dd>{shownBoard.serial_number || "Unassigned"}</dd>
            </>}
          </dl>
        )}
        {board?.kind === "blank" && <p>{factoryOnly
          ? "Blank board verified. Push configuration to install the selected model’s firmware and assign its factory serial."
          : product ? "Blank board verified. Flash firmware to create its factory identity."
            : "Blank board verified. Choose the Lily model to create its factory identity."}</p>}
        {factoryOnly && board?.kind === "existing" && <p>This board is already in inventory. Use Flash over USB for firmware updates.</p>}
        {factoryOnly && board && board.kind !== "existing" && device?.model_key && device.model_key !== modelKey
          && <p>This board has pending setup for {device.name}. Select that model to resume.</p>}
        {board?.kind === "unknown" && !canReplace && !device?.factory_pending &&
          <p>Unrecognized flash data was found. Factory erase is unavailable for this board.</p>}
        {canReplace && <p>This board contains unrecognized flash data.</p>}
        {canReplace && (
          <label>
            <span><input type="checkbox" checked={eraseConfirmed} disabled={busy}
              onChange={(event) => setEraseConfirmed(event.target.checked)} />
              I confirm Lily can erase all existing firmware and data on this board.
            </span>
          </label>
        )}
        {supported && board.kind !== "existing" && !allowFactory && <p>Your role cannot create factory devices.</p>}
        {!factoryOnly && !product && supported && board.kind !== "existing" && allowFactory && (
          <label>
            Lily model
            <select value={modelKey} onChange={(event) => setModelKey(event.target.value)} disabled={busy || device?.factory_pending}>
              <option value="">Select model</option>
              {models.map((model) => <option key={model.key} value={model.key}>{model.name}</option>)}
            </select>
          </label>
        )}
        {!factoryOnly && board?.kind === "existing" && (
          <>
            <p>{device.name} · {board.serial_number}</p>
            {recovery && <p>A pending firmware update was found for this board. Resume it to finish the update.</p>}
            {!recovery && !resetReady && (
              <label>
                Existing device
                <select value={mode} disabled={busy} onChange={(event) => { setMode(event.target.value); setResetConfirmed(false); }}>
                  <option value="keep">Keep identity and settings</option>
                  {allowReset && device.owned && <option value="reset">Reset settings and keep identity</option>}
                </select>
              </label>
            )}
            {!recovery && mode === "reset" && !resetReady && (
              <>
                <p>Reset removes ownership, Wi-Fi settings, schedules, and downloaded audio. Lily must connect to the server to confirm completion before flashing.</p>
                <label><span><input type="checkbox" checked={resetConfirmed} disabled={busy} onChange={(event) => setResetConfirmed(event.target.checked)} /> I confirm the reset for {board.serial_number}</span></label>
              </>
            )}
          </>
        )}
        {!board && resetTarget && !completion && <p>{resetReady ? "Reset confirmed. Reconnect the same Lily board to install the update." : "Keep Lily powered and connected to Wi-Fi. Check again when it has had time to confirm the reset."}</p>}
        {progress && <div role="status">{progress}</div>}
        {error && <div className="alert error" role="alert">{error}</div>}
        {finished && <div className="alert success" role="status">Flash and reboot verified for {completion.serial_number}.{factoryOnly && <p>The device is in inventory and ready to pair in the Lily app.</p>}</div>}
        {!finished && completion && <p>Flash and reboot verified. Save the result to finish the inventory update.</p>}
        <div className="modal-actions">
          <button type="button" className="secondary-button" onClick={dismiss} disabled={busy}>{finished ? "Done" : "Close"}</button>
          {!board && !completion && (!resetTarget || resetReady) && <button type="button" className="primary-button" onClick={connect} disabled={busy || loadingModels || Boolean(modelLoadError)}>{factoryOnly ? "Connect COM port" : "Connect USB"}</button>}
          {!board && !completion && resetTarget && !resetReady && <button type="button" className="primary-button" onClick={() => perform(() => checkReset(resetTarget))} disabled={busy}>Check reset</button>}
          {board?.kind === "existing" && !recovery && mode === "reset" && !resetReady && <button type="button" className="primary-button" onClick={requestReset} disabled={busy || !resetConfirmed}>Reset device</button>}
          {board && <button type="button" className="secondary-button" disabled={busy} onClick={disconnectDetectedBoard}>Disconnect</button>}
          {showFactoryAction && <button type="button" className={canReplace ? "secondary-button danger-text" : "primary-button"}
            onClick={flash} disabled={busy || !canPush}>{factoryAction}</button>}
          {!factoryOnly && board?.kind === "existing" && (recovery || mode === "keep" || resetReady) &&
            <button type="button" className="primary-button" onClick={flash} disabled={busy || !modelKey}>
              {recovery ? "Resume firmware update" : "Flash firmware"}
            </button>}
          {completion && !finished && <button type="button" className="primary-button" onClick={() => perform(() => finish(completion))} disabled={busy}>Save result</button>}
        </div>
        <UsbFlashLog entries={log} />
      </div>
    </Modal>
  );
}
