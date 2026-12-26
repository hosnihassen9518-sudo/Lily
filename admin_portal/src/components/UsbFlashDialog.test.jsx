// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import UsbFlashDialog from "./UsbFlashDialog";
import { api } from "../services/api";
import * as usb from "../services/usbFlash";

vi.mock("../services/api", () => ({ api: {
  usbFlashModels: vi.fn(), usbFlashPrograms: vi.fn(), usbFlashDevice: vi.fn(), usbFlashFactoryStatus: vi.fn(), usbFlashRecovery: vi.fn(), usbFlashPackage: vi.fn(),
  usbFlashBuildLog: vi.fn(), usbFlashReset: vi.fn(), usbFlashComplete: vi.fn(),
} }));
vi.mock("../services/usbFlash", async (importOriginal) => ({
  ...await importOriginal(),
  closeBoard: vi.fn(), connectBoard: vi.fn(), factoryImageMatches: vi.fn(), validatePackage: vi.fn(),
  verifyBoot: vi.fn(), verifyResume: vi.fn(), requireReplaceableFlash: vi.fn(), eraseFactoryFlash: vi.fn(), writeFirmware: vi.fn(),
}));

const serial_number = "LILY-A1B2C3D4E5F60708";
const hardware = { board_type: "esp32_s3", chip: "ESP32-S3", mac: "11:22:33:44:55:66", flash_size: 16777216 };
const existing = { ...hardware, kind: "existing", serial_number, partition_sha256: "layout" };
const model = { key: "lily_v2", name: "Lily Light + Speaker" };
const connect = () => fireEvent.click(screen.getByRole("button", { name: "Connect USB" }));

beforeEach(() => {
  vi.resetAllMocks();
  api.usbFlashModels.mockResolvedValue([model]);
  api.usbFlashRecovery.mockResolvedValue(null);
  api.usbFlashDevice.mockResolvedValue({ model_key: model.key, name: model.name, owned: true });
  api.usbFlashPackage.mockResolvedValue({ serial_number, completion_token: "staged-package-token" });
  api.usbFlashBuildLog.mockResolvedValue({ entries: [] });
  api.usbFlashComplete.mockResolvedValue({ status: "completed" });
  usb.validatePackage.mockResolvedValue([]);
});
afterEach(cleanup);

describe("admin USB flashing", () => {
  it("requires a model and verifies factory boot before completing inventory", async () => {
    usb.connectBoard.mockResolvedValue({ board: { ...hardware, kind: "blank" } });
    render(<UsbFlashDialog allowFactory allowReset onClose={vi.fn()} />);
    connect();
    const select = await screen.findByLabelText("Lily model");
    expect(screen.getByRole("button", { name: "Flash firmware" }).disabled).toBe(true);
    fireEvent.change(select, { target: { value: model.key } });
    fireEvent.click(screen.getByRole("button", { name: "Flash firmware" }));
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith({ diagnostic_id: expect.any(String), ...hardware, model_key: model.key, mode: "blank" });
    expect(usb.verifyBoot).toHaveBeenCalledWith(expect.anything(), serial_number, expect.any(Function));
    expect(api.usbFlashComplete).toHaveBeenCalledWith({ mac: hardware.mac, serial_number, mode: "blank", completion_token: "staged-package-token" });
    expect(usb.verifyBoot.mock.invocationCallOrder[0]).toBeLessThan(api.usbFlashComplete.mock.invocationCallOrder[0]);
  });

  it("flashes a blank board using the selected product and its shared program profile", async () => {
    usb.connectBoard.mockResolvedValue({ board: { ...hardware, kind: "blank" } });
    render(<UsbFlashDialog product={{ key: "bear", name: "Bear", firmware_profile: "lily_v2" }}
      allowFactory onClose={vi.fn()} />);
    connect();
    fireEvent.click(await screen.findByRole("button", { name: "Flash firmware" }));
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith({ diagnostic_id: expect.any(String), ...hardware, model_key: "bear", mode: "blank" });
    expect(usb.validatePackage).toHaveBeenCalledWith(expect.anything(), expect.anything(), "blank", "bear", "lily_v2");
  });

  it("rejects a board from a different product before writing or requesting a reset", async () => {
    usb.connectBoard.mockResolvedValue({ board: existing });
    render(<UsbFlashDialog product={{ key: "bear", name: "Bear" }} allowFactory allowReset onClose={vi.fn()} />);
    connect();
    await screen.findByText("This board belongs to Lily Light + Speaker. Open that product to flash it.");
    expect(screen.getByText("ESP32-S3 N16R8")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Flash firmware" })).toBeNull();
    expect(api.usbFlashPackage).not.toHaveBeenCalled();
    expect(api.usbFlashReset).not.toHaveBeenCalled();
  });

  it("shows a supported XIAO C6 and uses the detected profile for the factory package", async () => {
    const xiao = { ...hardware, board_type: "xiao_esp32_c6", chip: "ESP32-C6", flash_size: 4194304 };
    usb.connectBoard.mockResolvedValue({ board: { ...xiao, kind: "blank" } });
    render(<UsbFlashDialog product={model} allowFactory onClose={vi.fn()} />);
    connect();
    expect(usb.connectBoard).toHaveBeenCalledWith(expect.any(Function));
    expect(await screen.findByText("Seeed Studio XIAO ESP32-C6")).toBeTruthy();
    expect(screen.getByText("Supported")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: "Flash firmware" }));
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith({ diagnostic_id: expect.any(String), ...xiao, model_key: model.key, mode: "blank" });
  });

  it("shows unsupported hardware without exposing flash or recovery actions", async () => {
    usb.connectBoard.mockResolvedValue({ board: {
      chip: "ESP32-C6", flash_size: 8 * 1024 * 1024, kind: "unsupported",
      reason: "Lily has no firmware profile for this chip and flash size.",
    } });
    render(<UsbFlashDialog product={model} allowFactory onClose={vi.fn()} />);
    connect();
    expect(await screen.findByText("Unsupported")).toBeTruthy();
    expect(screen.getByText("ESP32-C6")).toBeTruthy();
    expect(screen.getByText("8 MiB")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Flash firmware" })).toBeNull();
    expect(api.usbFlashRecovery).not.toHaveBeenCalled();
    expect(api.usbFlashPackage).not.toHaveBeenCalled();
  });

  it("defaults to keeping identity and settings", async () => {
    usb.connectBoard.mockResolvedValue({ board: existing });
    render(<UsbFlashDialog onClose={vi.fn()} />);
    connect();
    expect((await screen.findByLabelText("Existing device")).value).toBe("keep");
    fireEvent.click(screen.getByRole("button", { name: "Flash firmware" }));
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith({ diagnostic_id: expect.any(String), ...hardware, model_key: model.key, mode: "keep", serial_number, partition_sha256: "layout" });
    expect(api.usbFlashReset).not.toHaveBeenCalled();
  });

  it("requires reset confirmation, releases serial and waits for reset completion", async () => {
    usb.connectBoard.mockResolvedValue({ board: existing });
    api.usbFlashReset.mockResolvedValueOnce({ status: "pending" }).mockResolvedValueOnce({ status: "completed" });
    render(<UsbFlashDialog allowFactory allowReset onClose={vi.fn()} />);
    connect();
    fireEvent.change(await screen.findByLabelText("Existing device"), { target: { value: "reset" } });
    const reset = screen.getByRole("button", { name: "Reset device" });
    expect(reset.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(reset);
    const check = await screen.findByRole("button", { name: "Check reset" });
    await waitFor(() => expect(check.disabled).toBe(false));
    expect(usb.closeBoard.mock.invocationCallOrder[0]).toBeLessThan(api.usbFlashReset.mock.invocationCallOrder[0]);
    expect(api.usbFlashPackage).not.toHaveBeenCalled();
    fireEvent.click(check);
    await screen.findByRole("button", { name: "Connect USB" });
    connect();
    fireEvent.click(await screen.findByRole("button", { name: "Flash firmware" }));
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith(expect.objectContaining({ mode: "reset", serial_number }));
  });

  it("verifies a pending factory recovery before writing and does not complete a failed boot", async () => {
    usb.connectBoard.mockResolvedValue({ board: existing });
    api.usbFlashDevice.mockResolvedValue({ model_key: model.key, name: model.name, factory_pending: true });
    usb.verifyBoot.mockRejectedValue(new Error("Boot identity missing"));
    render(<UsbFlashDialog allowFactory onClose={vi.fn()} />);
    connect();
    fireEvent.click(await screen.findByRole("button", { name: "Resume factory flash" }));
    await screen.findByText("Boot identity missing");
    expect(api.usbFlashPackage).toHaveBeenCalledWith({ diagnostic_id: expect.any(String), ...hardware, model_key: model.key, mode: "blank", resume: true });
    expect(usb.verifyResume.mock.invocationCallOrder[0]).toBeLessThan(usb.writeFirmware.mock.invocationCallOrder[0]);
    expect(api.usbFlashComplete).not.toHaveBeenCalled();
  });

  it("confirms a previously booted matching factory image without overwriting initialized data", async () => {
    usb.connectBoard.mockResolvedValue({ board: existing });
    api.usbFlashDevice.mockResolvedValue({ model_key: model.key, name: model.name, factory_pending: true, replace_flash: true });
    usb.factoryImageMatches.mockResolvedValue(true);
    render(<UsbFlashDialog allowFactory onClose={vi.fn()} />);
    connect();
    const resume = await screen.findByRole("button", { name: "Resume factory flash" });
    expect(screen.queryByRole("checkbox", { name: /confirm Lily can erase/ })).toBeNull();
    fireEvent.click(resume);
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(usb.verifyBoot).toHaveBeenCalled();
    expect(usb.verifyResume).not.toHaveBeenCalled();
    expect(usb.eraseFactoryFlash).not.toHaveBeenCalled();
    expect(usb.writeFirmware).not.toHaveBeenCalled();
  });

  it("resumes an existing app-only update after the interrupted app loses its serial", async () => {
    usb.connectBoard.mockResolvedValue({ board: { ...hardware, kind: "unknown", partition_sha256: "layout", appSize: 0x300000 } });
    api.usbFlashRecovery.mockResolvedValue({ serial_number, model_key: model.key, name: model.name, mode: "keep", partition_sha256: "layout" });
    render(<UsbFlashDialog onClose={vi.fn()} />);
    connect();
    fireEvent.click(await screen.findByRole("button", { name: "Resume firmware update" }));
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith({ diagnostic_id: expect.any(String), ...hardware, mode: "keep", model_key: model.key, serial_number, partition_sha256: "layout", resume: true });
    expect(usb.verifyResume).not.toHaveBeenCalled();
  });
});

describe("Add device over COM", () => {
  it("detects the board before requiring model selection for factory flashing", async () => {
    usb.connectBoard.mockResolvedValue({ board: { ...hardware, kind: "blank" } });
    render(<UsbFlashDialog factoryOnly allowFactory onClose={vi.fn()} />);
    const select = await screen.findByLabelText("Lily model");
    const connectPort = screen.getByRole("button", { name: "Connect COM port" });
    expect(connectPort.disabled).toBe(false);
    expect(screen.queryByRole("button", { name: "Push configuration" })).toBeNull();

    fireEvent.click(connectPort);
    const push = await screen.findByRole("button", { name: "Push configuration" });
    expect(screen.getByText(hardware.mac)).toBeTruthy();
    expect(push.disabled).toBe(true);
    fireEvent.change(select, { target: { value: model.key } });
    expect(api.usbFlashPackage).not.toHaveBeenCalled();

    fireEvent.click(push);
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith({ diagnostic_id: expect.any(String), ...hardware, model_key: model.key, mode: "blank" });
    expect(usb.verifyBoot.mock.invocationCallOrder[0]).toBeLessThan(api.usbFlashComplete.mock.invocationCallOrder[0]);
  });

  it("requires confirmation and a validated factory package before erasing an unregistered board", async () => {
    usb.connectBoard.mockResolvedValue({ board: { ...hardware, kind: "unknown" } });
    api.usbFlashFactoryStatus.mockResolvedValue({ status: "available" });
    api.usbFlashPackage.mockResolvedValue({ serial_number, completion_token: "staged-token", replace_flash: true });
    render(<UsbFlashDialog factoryOnly allowFactory onClose={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText("Lily model"), { target: { value: model.key } });
    fireEvent.click(screen.getByRole("button", { name: "Connect COM port" }));
    const install = await screen.findByRole("button", { name: "Erase and install Lily" });
    expect(install.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: /confirm Lily can erase/ }));
    fireEvent.click(install);
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith({ diagnostic_id: expect.any(String), ...hardware, mode: "blank", model_key: model.key, replace_flash: true });
    expect(usb.requireReplaceableFlash).toHaveBeenCalledBefore(api.usbFlashPackage);
    expect(usb.validatePackage).toHaveBeenCalledBefore(usb.eraseFactoryFlash);
    expect(usb.eraseFactoryFlash).toHaveBeenCalledBefore(usb.writeFirmware);
  });

  it("shows failed server build diagnostics without erasing or writing to the board", async () => {
    const xiao = { ...hardware, board_type: "xiao_esp32_c6", chip: "ESP32-C6", flash_size: 4194304 };
    usb.connectBoard.mockResolvedValue({ board: { ...xiao, kind: "unknown" } });
    api.usbFlashFactoryStatus.mockResolvedValue({ status: "available" });
    let rejectBuild;
    api.usbFlashPackage.mockReturnValue(new Promise((_, reject) => { rejectBuild = reject; }));
    api.usbFlashBuildLog
      .mockResolvedValueOnce({ entries: [{ index: 1, message: "PlatformIO is compiling firmware." }] })
      .mockResolvedValueOnce({ entries: [
        { index: 2, message: "PlatformIO exited with code 1." },
        { index: 3, message: "Compiler error at esp32_device/src/main.cpp:42." },
      ] });
    render(<UsbFlashDialog product={model} allowFactory onClose={vi.fn()} />);
    connect();
    fireEvent.click(await screen.findByRole("checkbox", { name: /confirm Lily can erase/ }));
    fireEvent.click(screen.getByRole("button", { name: "Erase and install Lily" }));
    const output = screen.getByLabelText("Flash log");
    await waitFor(() => expect(output.value).toContain("[Server] PlatformIO is compiling firmware."), { timeout: 2500 });
    rejectBuild(new Error("The server could not build the firmware package."));
    await screen.findByText("The server could not build the firmware package.");

    expect(output.value).toContain("[USB] Detected ESP32-C6, 4 MiB flash.");
    expect(output.value).toContain("[Server] PlatformIO exited with code 1.");
    expect(output.value).toContain("[Server] Compiler error at esp32_device/src/main.cpp:42.");
    expect(output.value).toContain("[Error] The server could not build the firmware package.");
    const [{ diagnostic_id }] = api.usbFlashPackage.mock.calls[0];
    expect(api.usbFlashBuildLog).toHaveBeenNthCalledWith(1, diagnostic_id, 0, expect.any(AbortSignal));
    expect(api.usbFlashBuildLog).toHaveBeenNthCalledWith(2, diagnostic_id, 1, expect.any(AbortSignal));
    fireEvent.click(screen.getByRole("button", { name: "Copy log" }));
    await screen.findByText("Log selected. Use your keyboard to copy it.");
    expect(output.selectionEnd).toBe(output.value.length);
    expect(usb.eraseFactoryFlash).not.toHaveBeenCalled();
    expect(usb.writeFirmware).not.toHaveBeenCalled();
  });

  it("never erases when a prepared replacement cannot communicate with the board", async () => {
    usb.connectBoard.mockResolvedValue({ board: { ...hardware, kind: "unknown" } });
    api.usbFlashFactoryStatus.mockResolvedValue({ status: "prepared", model_key: model.key,
      factory_pending: true, replace_flash: true });
    api.usbFlashPackage.mockResolvedValue({ serial_number, completion_token: "staged-token", replace_flash: true });
    usb.verifyResume.mockRejectedValue(new Error("Serial connection lost."));
    render(<UsbFlashDialog factoryOnly allowFactory onClose={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText("Lily model"), { target: { value: model.key } });
    fireEvent.click(screen.getByRole("button", { name: "Connect COM port" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /confirm Lily can erase/ }));
    fireEvent.click(screen.getByRole("button", { name: "Resume configuration push" }));
    await screen.findByText("Serial connection lost.");
    expect(usb.eraseFactoryFlash).not.toHaveBeenCalled();
    expect(usb.writeFirmware).not.toHaveBeenCalled();
  });

  it("can resume a staged erase after it was interrupted before the old contents were erased", async () => {
    usb.connectBoard.mockResolvedValue({ board: { ...hardware, kind: "unknown" } });
    api.usbFlashFactoryStatus.mockResolvedValue({ status: "prepared", model_key: model.key,
      factory_pending: true, replace_flash: true });
    api.usbFlashPackage.mockResolvedValue({ serial_number, completion_token: "staged-token", replace_flash: true });
    usb.verifyResume.mockRejectedValue(new usb.FactoryResumeConflict("Old contents remain."));
    render(<UsbFlashDialog factoryOnly allowFactory onClose={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText("Lily model"), { target: { value: model.key } });
    fireEvent.click(screen.getByRole("button", { name: "Connect COM port" }));
    const resume = await screen.findByRole("button", { name: "Resume configuration push" });
    expect(resume.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: /confirm Lily can erase/ }));
    fireEvent.click(resume);
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith({ diagnostic_id: expect.any(String), ...hardware, model_key: model.key, mode: "blank", resume: true });
    expect(usb.requireReplaceableFlash).toHaveBeenCalledBefore(usb.eraseFactoryFlash);
    expect(usb.eraseFactoryFlash).toHaveBeenCalledBefore(usb.writeFirmware);
  });

  it("does not offer an erase or resume for a registered board with unrecognized flash", async () => {
    usb.connectBoard.mockResolvedValue({ board: { ...hardware, kind: "unknown" } });
    api.usbFlashFactoryStatus.mockResolvedValue({ status: "blocked" });
    render(<UsbFlashDialog factoryOnly allowFactory onClose={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Connect COM port" }));
    await screen.findByText(/Factory erase is unavailable/);
    expect(screen.queryByRole("button", { name: /erase and install|resume configuration/i })).toBeNull();
    expect(api.usbFlashPackage).not.toHaveBeenCalled();
  });

  it("shows an existing board but blocks factory provisioning for it", async () => {
    usb.connectBoard.mockResolvedValue({ board: existing });
    render(<UsbFlashDialog factoryOnly allowFactory onClose={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText("Lily model"), { target: { value: model.key } });
    fireEvent.click(screen.getByRole("button", { name: "Connect COM port" }));
    expect(await screen.findByText(serial_number)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Push configuration" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Reset device" })).toBeNull();
    expect(api.usbFlashPackage).not.toHaveBeenCalled();
  });
});

describe("guided USB flashing", () => {
  const speakerProgram = { key: "lily_v2", name: "Light + Music", revision: 2, profile: "lily_v2",
    firmware_target: "esp32_device", supported_boards: ["esp32_s3", "esp32_c3_supermini"],
    source_files: ["src/audio_player.cpp"] };

  beforeEach(() => {
    api.usbFlashPrograms.mockResolvedValue([speakerProgram]);
    api.usbFlashModels.mockResolvedValue([{ ...model, firmware_target: "esp32_device", firmware_program_key: "lily_v2" }]);
  });

  it("finds programs by code file, confirms an ambiguous C3 profile, and keeps the program for the next board", async () => {
    const c3 = { ...hardware, chip: "ESP32-C3", board_type: "xiao_esp32_c3", flash_size: 4194304 };
    const next = { ...hardware, mac: "11:22:33:44:55:77" };
    usb.connectBoard.mockResolvedValueOnce({ board: { ...c3, kind: "blank" } })
      .mockResolvedValueOnce({ board: { ...next, kind: "blank" } });
    render(<UsbFlashDialog guided allowFactory onClose={vi.fn()} />);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search programs" }), { target: { value: "audio_player.cpp buttons" } });
    fireEvent.click(await screen.findByRole("button", { name: /Light \+ Music/ }));
    expect(screen.getByText("ESP32-C3 SuperMini")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    connect();
    const profile = await screen.findByLabelText("ESP32-C3 board profile");
    const flash = screen.getByRole("button", { name: "Flash firmware" });
    expect(flash.disabled).toBe(true);
    fireEvent.change(profile, { target: { value: "esp32_c3_supermini" } });
    fireEvent.click(flash);
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenNthCalledWith(1, expect.objectContaining({
      board_type: "esp32_c3_supermini", program_key: "lily_v2", program_revision: 2, mac: c3.mac,
    }));

    fireEvent.click(screen.getByRole("button", { name: "Flash another board" }));
    expect(await screen.findByText("1 board flashed")).toBeTruthy();
    expect(screen.queryByRole("searchbox")).toBeNull();
    connect();
    fireEvent.click(await screen.findByRole("button", { name: "Flash firmware" }));
    await screen.findByText("2 boards flashed");
    expect(api.usbFlashPackage).toHaveBeenNthCalledWith(2, expect.objectContaining({
      board_type: "esp32_s3", program_key: "lily_v2", program_revision: 2, mac: next.mac,
    }));
  });

  it("requires explicit confirmation and a matching full package before replacing existing firmware", async () => {
    usb.connectBoard.mockResolvedValue({ board: existing });
    api.usbFlashDevice.mockResolvedValue({ model_key: model.key, name: model.name, owned: false });
    api.usbFlashPackage.mockResolvedValue({ serial_number, completion_token: "staged-token", replace_flash: true });
    render(<UsbFlashDialog guided allowReset onClose={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: /Light \+ Music/ }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    connect();
    fireEvent.change(await screen.findByLabelText("Existing device"), { target: { value: "replace" } });
    const replace = screen.getByRole("button", { name: "Erase and replace" });
    expect(replace.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: /Confirm erasing/ }));
    fireEvent.click(replace);
    await screen.findByText(`Flash and reboot verified for ${serial_number}.`);
    expect(api.usbFlashPackage).toHaveBeenCalledWith(expect.objectContaining({ mode: "replace", serial_number }));
    expect(usb.validatePackage).toHaveBeenCalledBefore(usb.eraseFactoryFlash);
    expect(usb.eraseFactoryFlash).toHaveBeenCalledBefore(usb.writeFirmware);
  });
});
