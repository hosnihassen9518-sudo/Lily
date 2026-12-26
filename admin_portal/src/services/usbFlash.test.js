import { createHash } from "node:crypto";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ESPLoader } from "esptool-js";
import { closeBoard, connectBoard, eraseFactoryFlash, findIdentity, probeBoard, requireReplaceableFlash, validatePackage, verifyBoot, verifyResume, writeFirmware } from "./usbFlash";

vi.mock("esptool-js", () => ({
  ESPLoader: vi.fn(),
  Transport: class {},
  UnexpectedChipIdError: class extends Error {},
  UnexpectedChipMagicError: class extends Error {},
}));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

const flashSize = 16 * 1024 * 1024;
const serial = "LILY-A1B2C3D4E5F60708";
const digest = (bytes, kind = "sha256") => createHash(kind).update(bytes).digest("hex");
const erased = (size) => new Uint8Array(size).fill(255);
const encoder = new TextEncoder();

function appImage(chipId = 9) {
  const image = new Uint8Array(128);
  const header = new DataView(image.buffer);
  image[0] = 0xe9;
  image[1] = 1;
  image[12] = chipId;
  header.setUint32(24, chipId === 13 ? 0x42000020 : 0x3c000020, true);
  header.setUint32(28, 96, true);
  image.set(encoder.encode(serial), 42);
  return image;
}

function partitionTable(entries = [[1, 0, 0xe000, 0x2000], [0, 0x10, 0x10000, 0x300000], [0, 0x11, 0x310000, 0x300000]]) {
  const table = erased(4096);
  const view = new DataView(table.buffer);
  for (const [index, [type, subtype, address, size]] of entries.entries()) {
    const offset = index * 32;
    view.setUint16(offset, 0x50aa, true);
    table[offset + 2] = type;
    table[offset + 3] = subtype;
    view.setUint32(offset + 4, address, true);
    view.setUint32(offset + 8, size, true);
  }
  return table;
}

function loaderFor(flash) {
  return {
    chip: {
      CHIP_NAME: "ESP32-S3",
      readMac: async () => "11:22:33:44:55:66",
      getChipFeatures: async () => ["Embedded PSRAM 8MB (AP_3v3)"],
    },
    detectFlashSize: async () => "16MB",
    flashSizeBytes: () => flash.length,
    flashMd5sum: async (address, size) => digest(flash.subarray(address, address + size), "md5"),
    readFlash: async (address, size) => flash.slice(address, address + size),
  };
}

const segment = (address, data) => ({ address, data_base64: Buffer.from(data).toString("base64"), sha256: digest(data) });

describe("USB flash guards", () => {
  it("reboots into normal firmware before releasing the serial port for a reset", async () => {
    const calls = [];
    await closeBoard({ port: { readable: true }, transport: {
      setDTR: async (value) => calls.push(["dtr", value]),
      setRTS: async (value) => calls.push(["rts", value]),
      disconnect: async () => calls.push(["disconnect"]),
    } });
    expect(calls).toEqual([["dtr", false], ["rts", true], ["rts", false], ["disconnect"]]);
  });
  it.each([
    [4, "blank"],
    [8, "unsupported"],
  ])("initializes C6 flash before measuring %i MiB", async (capacityMiB, kind) => {
    const port = {};
    const requestPort = vi.fn(async () => port);
    vi.stubGlobal("isSecureContext", true);
    vi.stubGlobal("navigator", { serial: { requestPort } });

    const loader = loaderFor(erased(capacityMiB * 1024 * 1024));
    loader.chip.CHIP_NAME = "ESP32-C6";
    loader.detectChip = vi.fn(async () => {});
    loader.runStub = vi.fn(async () => { loader.IS_STUB = true; });
    loader.detectFlashSize = vi.fn(async () => loader.IS_STUB ? `${capacityMiB}MB` : undefined);
    loader.romBaudrate = loader.baudrate = 115200;
    ESPLoader.mockImplementation(function () { return loader; });

    const session = await connectBoard(() => {});
    expect(session.board).toMatchObject({ chip: "ESP32-C6", flash_size: capacityMiB * 1024 * 1024, kind });
    expect(loader.runStub).toHaveBeenCalledBefore(loader.detectFlashSize);
  });

  it("reconnects once after a serial timeout during the C6 flash probe", async () => {
    const port = {};
    const requestPort = vi.fn(async () => port);
    vi.stubGlobal("isSecureContext", true);
    vi.stubGlobal("navigator", { serial: { requestPort } });
    const loader = loaderFor(erased(4 * 1024 * 1024));
    loader.chip.CHIP_NAME = "ESP32-C6";
    loader.detectChip = vi.fn(async () => {});
    loader.runStub = vi.fn(async () => { loader.IS_STUB = true; });
    loader.detectFlashSize = vi.fn(async () => "4MB");
    loader.changeBaud = vi.fn();
    const flashMd5sum = loader.flashMd5sum;
    loader.flashMd5sum = vi.fn(flashMd5sum).mockRejectedValueOnce(
      new Error("Serial data stream stopped: Possible serial noise or corruption."),
    );
    ESPLoader.mockImplementation(function () { return loader; });

    await expect(connectBoard(() => {})).resolves.toMatchObject({ board: { kind: "blank", chip: "ESP32-C6" } });
    expect(requestPort).toHaveBeenCalledTimes(1);
    expect(loader.detectChip).toHaveBeenCalledTimes(2);
    expect(loader.changeBaud).not.toHaveBeenCalled();
    expect(ESPLoader).toHaveBeenLastCalledWith(expect.objectContaining({
      baudrate: 115200, serialOptions: { bufferSize: 65536 },
    }));
  });

  it("reports the failing phase after a repeated serial interruption", async () => {
    vi.stubGlobal("isSecureContext", true);
    vi.stubGlobal("navigator", { serial: { requestPort: async () => ({}) } });
    const loader = {
      chip: { CHIP_NAME: "ESP32-C6" },
      detectChip: vi.fn(async () => {}),
      runStub: vi.fn(async () => { loader.IS_STUB = true; }),
      detectFlashSize: vi.fn().mockRejectedValue(new Error("Serial data stream stopped: Possible serial noise or corruption.")),
      flashMd5sum: vi.fn(),
    };
    ESPLoader.mockImplementation(function () { return loader; });

    await expect(connectBoard(() => {})).rejects.toThrow("The USB connection was interrupted while identifying the flash.");
    expect(loader.detectChip).toHaveBeenCalledTimes(2);
    expect(loader.flashMd5sum).not.toHaveBeenCalled();
  });

  it("leaves secure download mode untouched", async () => {
    vi.stubGlobal("isSecureContext", true);
    vi.stubGlobal("navigator", { serial: { requestPort: async () => ({}) } });
    const loader = {
      chip: { CHIP_NAME: "ESP32-C6" },
      secureDownloadMode: true,
      detectChip: vi.fn(async () => {}),
      detectFlashSize: vi.fn(),
      runStub: vi.fn(),
    };
    ESPLoader.mockImplementation(function () { return loader; });

    const session = await connectBoard(() => {});
    expect(session.board).toMatchObject({ kind: "unsupported", reason: expect.stringContaining("Secure download mode") });
    expect(loader.runStub).not.toHaveBeenCalled();
    expect(loader.detectFlashSize).not.toHaveBeenCalled();
  });

  it("recognizes a unique compiled serial and rejects ambiguous app identity", () => {
    expect(findIdentity(appImage())).toBe(serial);
    expect(findIdentity(encoder.encode(`${serial}\0LILY-1111111111111111\0`))).toBeNull();
  });

  it("distinguishes a fully erased board, unrecognized flash and an existing Lily", async () => {
    const flash = erased(flashSize);
    const loader = loaderFor(flash);
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({ kind: "blank" });
    flash[flash.length - 1] = 0;
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({ kind: "unknown" });
    const table = partitionTable();
    flash.set(table, 0x8000);
    flash.set(appImage(), 0x10000);
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({ kind: "existing", serial_number: serial, partition_sha256: digest(table) });
    flash[0x310000] = 0;
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({ kind: "unknown" });
  }, 15000);

  it("probes a XIAO with a single app and initialized OTA metadata", async () => {
    const flash = erased(4 * 1024 * 1024);
    const loader = loaderFor(flash);
    loader.chip.CHIP_NAME = "ESP32-C3";
    const boardType = "xiao_esp32_c3";
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({ kind: "blank", board_type: boardType });
    const table = partitionTable([[1, 0, 0xe000, 0x2000], [0, 0x10, 0x10000, 0x200000]]);
    flash.set(table, 0x8000);
    flash.set(appImage(5), 0x10000);
    flash[0xe000] = 1;
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({
      kind: "existing", serial_number: serial, appSize: 0x200000, partition_sha256: digest(table),
    });
  });

  it("identifies C6, reads its mapped serial, and reports unsupported flash sizes", async () => {
    const flash = erased(4 * 1024 * 1024);
    const loader = loaderFor(flash);
    loader.chip.CHIP_NAME = "ESP32-C6";
    const table = partitionTable([[1, 0, 0xe000, 0x2000], [0, 0x10, 0x10000, 0x200000]]);
    flash.set(table, 0x8000);
    flash.set(appImage(13), 0x10000);
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({
      kind: "existing", board_type: "xiao_esp32_c6", serial_number: serial, partition_sha256: digest(table),
    });
    loader.flashSizeBytes = () => 8 * 1024 * 1024;
    loader.readFlash = vi.fn();
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({
      kind: "unsupported", chip: "ESP32-C6", flash_size: 8 * 1024 * 1024,
    });
    expect(loader.readFlash).not.toHaveBeenCalled();
  });

  it("reports S3 with missing PSRAM and secure download mode as unsupported", async () => {
    const loader = loaderFor(erased(flashSize));
    loader.chip.getChipFeatures = async () => [];
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({
      kind: "unsupported", chip: "ESP32-S3", reason: expect.stringContaining("PSRAM"),
    });
    loader.secureDownloadMode = true;
    loader.detectFlashSize = vi.fn();
    await expect(probeBoard(loader, () => {})).resolves.toMatchObject({
      kind: "unsupported", reason: expect.stringContaining("Secure download mode"),
    });
    expect(loader.detectFlashSize).not.toHaveBeenCalled();
  });

  it.each([
    ["ESP32-C3", "xiao_esp32_c3", 5, 0x210000, 0x1e0000],
    ["ESP32-C6", "xiao_esp32_c6", 13, 0x290000, 0x160000],
  ])("validates the %s image chip and factory filesystem address", async (chip, board_type, chipId, fsAddress, fsSize) => {
    const target = { chip, board_type, flash_size: 4 * 1024 * 1024 };
    const table = partitionTable([[1, 0, 0xe000, 0x2000], [0, 0x10, 0x10000, fsAddress - 0x10000], [1, 0x82, fsAddress, fsSize]]);
    const boot = appImage(chipId);
    boot[2] = 2;
    const pkg = { ...target, model_key: "lily_v2", serial_number: serial, partition_sha256: digest(table),
      segments: [segment(0, boot), segment(0x8000, table.subarray(0, 3072)), segment(0x10000, appImage(chipId)),
        segment(fsAddress, erased(fsSize))] };
    await expect(validatePackage(pkg, target, "blank", "lily_v2")).resolves.toHaveLength(4);
    await expect(validatePackage({ ...pkg, board_type: "esp32_s3" }, target, "blank", "lily_v2")).rejects.toThrow();
    const wrongChip = [...pkg.segments];
    wrongChip[2] = segment(0x10000, appImage());
    await expect(validatePackage({ ...pkg, segments: wrongChip }, target, "blank", "lily_v2")).rejects.toThrow();
  });

  it.each(["esp32_s3", "xiao_esp32_c3", "xiao_esp32_c6"])(
    "reopens %s after USB re-enumeration and requests the running firmware identity",
    async (board_type) => {
      const port = { readable: null, writable: null, close: vi.fn(async () => {
        port.readable = null;
        port.writable = null;
      }) };
      port.open = vi.fn()
        .mockRejectedValueOnce(new DOMException("USB disconnected", "NetworkError"))
        .mockImplementationOnce(async () => {
          port.readable = new ReadableStream();
          port.writable = new WritableStream();
        })
        .mockImplementationOnce(async () => {
          let input;
          port.readable = new ReadableStream({ start(controller) { input = controller; } });
          port.writable = new WritableStream({ write(data) {
            expect(new TextDecoder().decode(data)).toBe("LILY?\n");
            input.enqueue(encoder.encode("Lily identity: serial=LILY-1111111111111111\r\n"));
            input.enqueue(encoder.encode("Lily identity: "));
            input.enqueue(encoder.encode(`serial=${serial}\r\n`));
          } });
        });
      const transport = {
        disconnect: vi.fn(), setDTR: vi.fn(),
        setRTS: vi.fn()
          .mockResolvedValueOnce(undefined)
          .mockRejectedValueOnce(new DOMException("USB disconnected during reset", "NetworkError")),
      };
      const loader = { usesUsbJtagSerial: () => board_type === "esp32_s3" };
      await verifyBoot({ port, transport, loader, board: { board_type } }, serial);
      expect(port.open).toHaveBeenCalledTimes(3);
      expect(port.close).toHaveBeenCalledTimes(2);
      expect(transport.setDTR).toHaveBeenCalledTimes(1);
    },
  );

  it("accepts the one-time boot identity from previously flashed S3 firmware on UART", async () => {
    let input;
    const port = {
      readable: new ReadableStream({ start(controller) { input = controller; } }),
      writable: new WritableStream(),
      open: vi.fn(async () => {}), close: vi.fn(async () => {}),
    };
    const transport = {
      disconnect: vi.fn(), setDTR: vi.fn(), setRTS: vi.fn(async (reset) => {
        if (!reset) input.enqueue(encoder.encode(`Lily identity: serial=${serial}\n`));
      }),
    };
    const progress = vi.fn();
    await verifyBoot({ port, transport, board: { board_type: "esp32_s3" } }, serial, progress);
    expect(port.open).toHaveBeenCalledTimes(1);
    expect(progress).toHaveBeenCalledWith("Received the expected Lily boot identity.");
  });

  it("validates the app-only update and refuses wrong identity, region, layout and checksum", async () => {
    const board = { chip: "ESP32-S3", flash_size: flashSize, serial_number: serial, partition_sha256: digest(partitionTable()), appSize: 0x300000 };
    const app = segment(0x10000, appImage());
    const pkg = { ...board, model_key: "lily_v2", segments: [app] };
    await expect(validatePackage(pkg, board, "keep", "lily_v2")).resolves.toHaveLength(1);
    for (const invalid of [
      { ...pkg, serial_number: "LILY-1111111111111111" },
      { ...pkg, partition_sha256: "bad" },
      { ...pkg, segments: [{ ...app, address: 0xe000 }] },
      { ...pkg, segments: [{ ...app, sha256: "bad" }] },
    ]) await expect(validatePackage(invalid, board, "keep", "lily_v2")).rejects.toThrow();
  });

  it("resumes an interrupted matching factory package and rejects unrelated flash bytes", async () => {
    const flash = erased(0x20000);
    const data = appImage();
    const files = [{ address: 0x10000, data }];
    flash.set(data.subarray(0, 32), 0x10000);
    const loader = loaderFor(flash);
    await expect(verifyResume(loader, flash.length, files)).resolves.toBeUndefined();
    flash[0x10000] = 0;
    await expect(verifyResume(loader, flash.length, files)).rejects.toThrow("differs");
    flash[0x9000] = 0;
    await expect(verifyResume(loader, flash.length, files)).rejects.toThrow("outside");
  });

  it("protects a Lily application even when the partition table is damaged", async () => {
    const bytes = erased(4 * 1024 * 1024);
    bytes.set(appImage(13), 0x10000);
    const loader = loaderFor(bytes);
    const board = { kind: "unknown", board_type: "xiao_esp32_c6", flash_size: bytes.length };
    await expect(requireReplaceableFlash({ board, loader })).rejects.toThrow("Existing Lily firmware was found");
    bytes.fill(255, 0x10000, 0x10080);
    await expect(requireReplaceableFlash({ board, loader })).resolves.toBeUndefined();
  });

  it("checks the chip is erased before proceeding with a factory write", async () => {
    const bytes = erased(4096);
    bytes[0] = 0;
    const loader = { ...loaderFor(bytes), eraseFlash: vi.fn(async () => {}) };
    const board = { mac: "11:22:33:44:55:66", flash_size: bytes.length };
    await expect(eraseFactoryFlash({ board: { ...board, mac: "11:22:33:44:55:67" }, loader })).rejects.toThrow("board changed");
    expect(loader.eraseFlash).not.toHaveBeenCalled();
    await expect(eraseFactoryFlash({ board, loader })).rejects.toThrow("erase could not be verified");
    loader.eraseFlash.mockImplementation(async () => { bytes.fill(255); });
    await expect(eraseFactoryFlash({ board, loader })).resolves.toBeUndefined();
  });

  it("uses checksum verification without erasing unrelated regions", async () => {
    const loader = { writeFlash: vi.fn() };
    const files = [{ address: 0x10000, data: appImage() }];
    await writeFirmware({ loader }, files, () => {});
    expect(loader.writeFlash).toHaveBeenCalledWith(expect.objectContaining({ fileArray: files, eraseAll: false, flashMode: "keep" }));
    expect(loader.writeFlash.mock.calls[0][0].calculateMD5Hash(files[0].data)).toBe(digest(files[0].data, "md5"));
  });
});
