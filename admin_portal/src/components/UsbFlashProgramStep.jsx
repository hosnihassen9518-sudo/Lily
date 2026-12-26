import React, { useState } from "react";
import { CalendarClock, ChevronRight, CircuitBoard, Lightbulb, Music2, Palette, Search, ToggleLeft } from "lucide-react";
import { USB_BOARDS } from "../services/usbFlash";

const featured = ["lily_light", "lily_rgb_light", "lily_sound_light", "lily_normal_light", "lily_led_strip", "lily_v2", "lily_scheduled_light"];
const featureCards = {
  white: { name: "White light", icon: Lightbulb, detail: "White output on addressable LEDs." },
  dim: { name: "Brightness", icon: ToggleLeft, detail: "Tap to toggle power and hold to dim." },
  effects: { name: "Animations", icon: Palette, detail: "Double tap for color and triple tap for solid, breathe or rainbow." },
  mp3: { name: "Local MP3", icon: Music2, detail: "Use the music button to play or stop a stored track." },
  app: { name: "Mobile app", icon: CircuitBoard, detail: "BLE setup and Wi-Fi control over MQTT." },
  light: { name: "On/off lighting", icon: Lightbulb, detail: "One GPIO for a regular LED." },
  rgb: { name: "RGB lighting", icon: Palette, detail: "One data pin for addressable LEDs." },
  music: { name: "Music", icon: Music2, detail: "Three I²S pins for a speaker amplifier." },
  buttons: { name: "Touch buttons", icon: ToggleLeft, detail: "Two inputs for local light and music control." },
  schedule: { name: "Scheduling", icon: CalendarClock, detail: "Run lighting actions on a schedule." },
};

export function programFeatures(program) {
  if (program.profile === "lily_light") return ["white", "dim", "schedule", "app"];
  if (program.profile === "lily_rgb_light") return ["rgb", "dim", "effects", "schedule", "app"];
  if (program.profile === "lily_sound_light") return ["rgb", "dim", "effects", "mp3", "buttons", "schedule", "app"];
  if (program.profile === "lily_v2") return ["rgb", "music", "buttons", "schedule"];
  if (program.profile === "lily_led_strip") return ["rgb", "schedule"];
  return Number(program.variables?.LILY_ENABLE_SCHEDULES) ? ["light", "schedule"] : ["light"];
}

export const boardSpecs = {
  esp32_s3: { pins: 36, features: ["Wi-Fi", "BLE", "I²S", "8 MiB PSRAM", "Native USB and UART"] },
  xiao_esp32_c3: { pins: 11, features: ["Wi-Fi", "BLE", "I²S", "Native USB"] },
  xiao_esp32_c6: { pins: 11, features: ["Wi-Fi 6", "BLE", "I²S", "Native USB"] },
  esp32_c3_supermini: { pins: 13, features: ["Wi-Fi", "BLE", "I²S", "Native USB"] },
};

export function UsbFlashSteps({ current, percent }) {
  return (
    <div className="flash-steps">
      <ol aria-label="USB flashing steps">
        {["Program", "Board", "Deploy"].map((label, index) => (
          <li key={label} aria-current={index === current ? "step" : undefined} className={index <= current ? "reached" : ""}>
            <span>{index + 1}</span>{label}
          </li>
        ))}
      </ol>
      <progress aria-label="USB flashing progress" value={percent} max={100} />
    </div>
  );
}

export default function UsbFlashProgramStep({ programs, selected, onSelect, onNext, onClose, loading, error, onRetry }) {
  const [query, setQuery] = useState("");
  const [showAll, setShowAll] = useState(false);
  const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const pinned = featured.map((key) => programs.find((program) => program.key === key)).filter(Boolean);
  const visible = terms.length ? programs.filter((program) => {
    const features = programFeatures(program).map((key) => featureCards[key].name);
    const searchable = [program.name, program.description, program.key, program.profile, program.firmware_target,
      ...(program.source_files ?? []), ...features].join(" ").toLowerCase();
    return terms.every((term) => searchable.includes(term));
  }) : showAll ? programs : pinned;
  const features = selected ? programFeatures(selected) : [];
  return (
    <>
      <div className="flash-program-heading">
        <h3>Choose a firmware program</h3>
        <label className="flash-search">
          <span><Search size={16} aria-hidden="true" /> Search programs</span>
          <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Name, feature, or code" />
        </label>
      </div>
      {loading && <p role="status">Loading firmware programs…</p>}
      {error && <div role="alert" className="alert error">{error} <button type="button" className="secondary-button" onClick={onRetry}>Retry</button></div>}
      {!loading && !error && !visible.length && <p>No matching firmware programs.</p>}
      <div className="flash-program-grid">
        {visible.map((program) => {
          const Icon = featureCards[programFeatures(program)[0]].icon;
          return (
            <button type="button" className="flash-program-card" aria-pressed={selected?.key === program.key}
              key={program.key} onClick={() => onSelect(program.key)}>
              <Icon size={20} aria-hidden="true" />
              <span><strong>{program.name}</strong><small>Revision {program.revision}</small></span>
            </button>
          );
        })}
      </div>
      {!terms.length && programs.length > pinned.length &&
        <button type="button" className="secondary-button flash-all-programs" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Show featured programs" : "Show all programs"}
        </button>}
      {selected && (
        <section className="flash-program-details" aria-label="Selected program">
          <h3>{selected.name}</h3>
          {selected.description && <p>{selected.description}</p>}
          <div className="flash-program-grid">
            {features.map((key) => {
              const { name, icon: Icon, detail } = featureCards[key];
              return <div className="flash-feature-card" key={key}><Icon size={20} aria-hidden="true" />
                <span><strong>{name}</strong><small>{detail}</small></span></div>;
            })}
          </div>
          <h4>Supported boards</h4>
          <div className="flash-board-list">
            {(selected.supported_boards ?? []).map((key) => <span key={key}><CircuitBoard size={16} aria-hidden="true" />{USB_BOARDS[key]?.label}</span>)}
            {!selected.supported_boards?.length && <p>No supported board matches this program’s wiring.</p>}
          </div>
        </section>
      )}
      <div className="modal-actions">
        <button type="button" className="secondary-button" onClick={onClose}>Close</button>
        <button type="button" className="primary-button" disabled={loading || Boolean(error) || !selected?.supported_boards?.length} onClick={onNext}>
          Next <ChevronRight size={16} aria-hidden="true" />
        </button>
      </div>
    </>
  );
}
