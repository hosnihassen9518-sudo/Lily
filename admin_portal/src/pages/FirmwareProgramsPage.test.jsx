// @vitest-environment jsdom
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import FirmwareProgramsPage from "./FirmwareProgramsPage";
import { api } from "../services/api";

vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ can: () => true }) }));
vi.mock("../services/api", () => ({ api: { firmwarePrograms: vi.fn(), saveFirmwareProgram: vi.fn() } }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

it("uploads a program ZIP with editable numeric build variables", async () => {
  api.firmwarePrograms.mockResolvedValue({
    programs: [],
    profiles: [{
      key: "lily_led_strip", name: "RGB Light",
      variables: [{ key: "LED_PIN", label: "LED GPIO", default: 18, min: 0, max: 48 }],
    }],
  });
  api.saveFirmwareProgram.mockResolvedValue({
    key: "gaming_rgb", name: "Gaming RGB", profile: "lily_led_strip", revision: 1,
    variables: { LED_PIN: 21, LILY_USER_SPEED: 3 }, source_files: ["src/main.cpp"],
  });
  render(<FirmwareProgramsPage />);
  await screen.findByText("No programs available.");
  fireEvent.click(screen.getByRole("button", { name: "Add program" }));
  fireEvent.change(screen.getByLabelText("Program key"), { target: { value: "gaming_rgb" } });
  fireEvent.change(screen.getByLabelText("Program name"), { target: { value: "Gaming RGB" } });
  fireEvent.change(screen.getByLabelText("Build profile"), { target: { value: "lily_led_strip" } });
  expect(screen.getByLabelText("LED GPIO").value).toBe("18");
  fireEvent.change(screen.getByLabelText("LED GPIO"), { target: { value: "21" } });
  fireEvent.change(screen.getByLabelText("Custom variable name"), { target: { value: "LILY_USER_SPEED" } });
  fireEvent.click(screen.getByRole("button", { name: "Add variable" }));
  fireEvent.change(screen.getByLabelText("LILY_USER_SPEED"), { target: { value: "3" } });
  const file = new File(["example"], "gaming.zip", { type: "application/zip" });
  fireEvent.change(screen.getByLabelText("Upload ZIP"), { target: { files: [file] } });
  fireEvent.click(screen.getByRole("button", { name: "Save program" }));
  await waitFor(() => expect(api.saveFirmwareProgram).toHaveBeenCalledWith(
    expect.objectContaining({ key: "gaming_rgb", variables: { LED_PIN: 21, LILY_USER_SPEED: 3 } }),
    file,
  ));
  expect(await screen.findByText("ZIP · 1 file")).toBeTruthy();
});

it("distinguishes Rev N lighting, animation and local music features", async () => {
  const profiles = ["lily_light", "lily_rgb_light", "lily_sound_light"].map((key) => ({ key, name: key, variables: [] }));
  api.firmwarePrograms.mockResolvedValue({
    profiles,
    programs: profiles.map(({ key }) => ({ key, name: key, profile: key, variables: {}, revision: 1, source_files: [] })),
  });
  render(<FirmwareProgramsPage />);
  expect(await screen.findAllByText("BLE setup")).toHaveLength(3);
  expect(screen.getAllByText("Solid, breathe, rainbow")).toHaveLength(2);
  expect(screen.getAllByText("Local MP3 and volume")).toHaveLength(1);
  fireEvent.click(screen.getByLabelText("Open lily_sound_light"));
  expect(screen.getByText(/Streaming is unavailable/)).toBeTruthy();
});
