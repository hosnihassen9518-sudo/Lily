import { md5 } from "@noble/hashes/legacy.js";

export const DEFAULT_BOARD = "esp32_s3";
const XIAO_BOARD = "xiao_esp32_c3";
const XIAO_C6_BOARD = "xiao_esp32_c6";
export const SUPERMINI_BOARD = "esp32_c3_supermini";
export const USB_BOARDS = {
  [DEFAULT_BOARD]: { label: "ESP32-S3 N16R8", chip: "ESP32-S3", chipId: 9, flashSize: 16 * 1024 * 1024, audioFs: 0x610000 },
  [XIAO_BOARD]: { label: "Seeed Studio XIAO ESP32-C3", chip: "ESP32-C3", chipId: 5, flashSize: 4 * 1024 * 1024, audioFs: 0x210000, xiao: true },
  [SUPERMINI_BOARD]: { label: "ESP32-C3 SuperMini", chip: "ESP32-C3", chipId: 5, flashSize: 4 * 1024 * 1024, audioFs: 0x210000, xiao: true },
  [XIAO_C6_BOARD]: { label: "Seeed Studio XIAO ESP32-C6", chip: "ESP32-C6", chipId: 13, flashSize: 4 * 1024 * 1024, audioFs: 0x290000, xiao: true },
};
const PARTITION_ADDRESS = 0x8000;
const APP_ADDRESS = 0x10000;
const OTA_ADDRESS = 0xe000;
const OTA_SIZE = 0x2000;
const BOOT_APP0_SHA256 = "f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0";
const SECTOR_SIZE = 4096;
const erasedSector = new Uint8Array(SECTOR_SIZE).fill(255);
const serialPattern = /^LILY-[0-9A-F]{16}$/;

const hex = (bytes) => Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
const md5Hex = (bytes) => hex(md5(bytes));
const sha256 = async (bytes) => hex(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)));

function erasedMd5(length) {
  const hash = md5.create();
  while (length > 0) {
    const size = Math.min(length, erasedSector.length);
    hash.update(erasedSector.subarray(0, size));
    length -= size;
  }
  return hex(hash.digest());
}

// Read only app identity strings. Application bytes can contain private keys.
function scanIdentities(bytes) {
  const prefix = [76, 73, 76, 89, 45];
  const matches = new Set();
  for (let offset = 0; offset + 21 < bytes.length; offset++) {
    if (bytes[offset + 21] !== 0 || !prefix.every((byte, index) => bytes[offset + index] === byte)) continue;
    const serial = String.fromCharCode(...bytes.subarray(offset, offset + 21));
    if (serialPattern.test(serial)) matches.add(serial);
  }
  return matches;
}

export function findIdentity(bytes) {
  const matches = scanIdentities(bytes);
  return matches.size === 1 ? matches.values().next().value : null;
}

function hasChipHeader(bytes, target) {
  return bytes.length >= 24 && bytes[0] === 0xe9 && bytes[12] === target.chipId && bytes[13] === 0;
}

function partitions(bytes, flashSize) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const entries = [];
  for (let cursor = 0; cursor + 32 <= bytes.length; cursor += 32) {
    const magic = view.getUint16(cursor, true);
    if (magic === 0xffff || magic === 0xebeb) break;
    if (magic !== 0x50aa) return [];
    const address = view.getUint32(cursor + 4, true);
    const size = view.getUint32(cursor + 8, true);
    if (!size || address % SECTOR_SIZE || size % SECTOR_SIZE || address + size > flashSize) return [];
    entries.push({ type: bytes[cursor + 2], subtype: bytes[cursor + 3], address, size });
  }
  entries.sort((a, b) => a.address - b.address);
  return entries.some((entry, index) => index && entries[index - 1].address + entries[index - 1].size > entry.address)
    ? [] : entries;
}

async function readExact(loader, address, size) {
  const bytes = await loader.readFlash(address, size);
  if (bytes.length !== size) throw new Error("The ESP32 returned an incomplete flash read.");
  return bytes;
}

async function appIdentities(loader, app, target) {
  const header = await readExact(loader, app.address, 24);
  if (!hasChipHeader(header, target) || header[1] < 1 || header[1] > 16) return null;
  const identities = new Set();
  // C6 uses a unified flash mapping for code and read-only data.
  const [mappedStart, mappedEnd] = target.chip === "ESP32-C6" ? [0x42000000, 0x43000000] : [0x3c000000, 0x3e000000];
  let offset = 24;
  for (let segment = 0; segment < header[1]; segment++) {
    if (offset + 8 > app.size) return null;
    const info = await readExact(loader, app.address + offset, 8);
    const length = new DataView(info.buffer, info.byteOffset, 8).getUint32(4, true);
    offset += 8;
    if (length > app.size - offset) return null;
    // The compiled factory serial is in a flash-mapped segment.
    const loadAddress = new DataView(info.buffer, info.byteOffset, 8).getUint32(0, true);
    if (loadAddress >= mappedStart && loadAddress < mappedEnd) {
      const data = new Uint8Array(length);
      for (let chunk = 0; chunk < length; chunk += 65536) {
        const bytes = await readExact(loader, app.address + offset + chunk, Math.min(65536, length - chunk));
        data.set(bytes, chunk);
      }
      // Preserve boundary checks across all mapped segments rather than picking
      // the first serial string found in an image.
      for (const match of scanIdentities(data)) identities.add(match);
    }
    offset += length;
  }
  return identities;
}

function isSerialInterruption(error) {
  return ["NetworkError", "TimeoutError", "BufferOverrunError", "FramingError", "BreakError", "ParityError"].includes(error?.name)
    || /Serial data stream stopped|No serial data received|Possible serial noise|Invalid SLIP escape|^Corrupt data|^Digest mismatch|^Expected 16-byte readFlash digest|^Failed to connect with the device/.test(error?.message ?? "");
}

async function readBoardInfo(read) {
  try {
    return await read();
  } catch (error) {
    if (isSerialInterruption(error)) throw error;
    return null;
  }
}

async function detectBoard(loader) {
  const chip = loader.chip.CHIP_NAME;
  if (loader.secureDownloadMode) {
    return { chip, kind: "unsupported", reason: "Secure download mode prevents Lily from checking this board’s flash." };
  }
  const detectedSize = await readBoardInfo(() => loader.detectFlashSize());
  const flash_size = detectedSize ? loader.flashSizeBytes(detectedSize) : 0;
  const details = { chip, flash_size };
  const entry = Object.entries(USB_BOARDS).find(([, target]) => chip === target.chip && flash_size === target.flashSize);
  if (!entry) {
    const reason = flash_size
      ? "Lily has no firmware profile for this chip and flash size."
      : "Lily could not verify the flash size. Disconnect, put the board in USB bootloader mode, and try again.";
    return { ...details, kind: "unsupported", reason };
  }
  const [board_type] = entry;
  if (board_type === DEFAULT_BOARD && !(await loader.chip.getChipFeatures(loader))
    .some((feature) => feature.startsWith("Embedded PSRAM 8MB"))) {
    return { ...details, kind: "unsupported", reason: "Lily’s ESP32-S3 profile requires 8 MiB of embedded PSRAM." };
  }
  const mac = (await readBoardInfo(() => loader.chip.readMac(loader)))?.toLowerCase() ?? "";
  if (!/^(?:[\da-f]{2}:){5}[\da-f]{2}$/.test(mac)) {
    return { ...details, kind: "unsupported", reason: "Lily could not verify the board’s USB identity." };
  }
  return { ...details, board_type, mac };
}

export async function probeBoard(loader, progress, detectedBoard) {
  const board = detectedBoard ?? await detectBoard(loader);
  if (board.kind === "unsupported") return board;
  const { flash_size, board_type } = board;
  const target = USB_BOARDS[board_type];
  progress("Checking whether the board is blank…");
  if (await loader.flashMd5sum(0, flash_size) === erasedMd5(flash_size)) return { ...board, kind: "blank" };
  progress("Checking the partition layout and factory identity…");
  const table = await readExact(loader, PARTITION_ADDRESS, SECTOR_SIZE);
  const entries = partitions(table, flash_size);
  const app = entries.find(({ type, subtype, address }) => type === 0 && subtype === 0x10 && address === APP_ADDRESS);
  if (!app || !entries.some(({ type, subtype, address, size }) => type === 1 && subtype === 0 && address === OTA_ADDRESS && size === OTA_SIZE)) {
    return { ...board, kind: "unknown" };
  }
  const alternates = entries.filter((entry) => entry.type === 0 && entry !== app);
  if (target.xiao) {
    // The XIAO build has one app slot. The bootloader may initialize OTA
    // metadata after boot, but it cannot select a second app.
    if (alternates.length) return { ...board, kind: "unknown" };
  } else {
    const ota = await readExact(loader, OTA_ADDRESS, OTA_SIZE);
    if (!ota.every((byte) => byte === 255) && await sha256(ota) !== BOOT_APP0_SHA256) {
      return { ...board, kind: "unknown" };
    }
    for (const alternate of alternates) {
      if (await loader.flashMd5sum(alternate.address, alternate.size) !== erasedMd5(alternate.size)) return { ...board, kind: "unknown" };
    }
  }
  const identities = await appIdentities(loader, app, target);
  const serial_number = identities?.size === 1 ? identities.values().next().value : null;
  const layout = { partition_sha256: await sha256(table), appSize: app.size };
  if (!serial_number) return { ...board, ...layout, kind: "unknown" };
  return { ...board, ...layout, kind: "existing", serial_number };
}

export async function connectBoard(progress) {
  if (!globalThis.isSecureContext) {
    throw new Error(
      `To use USB over HTTP, trust ${window.location.origin} on this PC in Chrome or Edge. ` +
      "In chrome://flags/#unsafely-treat-insecure-origin-as-secure or " +
      "edge://flags/#unsafely-treat-insecure-origin-as-secure, enter this exact address, enable the option, and relaunch the browser.",
    );
  }
  if (!navigator.serial) throw new Error("Open the portal in desktop Chrome or Edge to access USB.");
  const port = await navigator.serial.requestPort();
  const { ESPLoader, Transport, UnexpectedChipIdError, UnexpectedChipMagicError } = await import("esptool-js");
  const terminal = { clean() {}, write() {}, writeLine() {} };

  for (const retry of [false, true]) {
    const transport = new Transport(port);
    const loader = new ESPLoader({ transport, terminal, baudrate: 115200, serialOptions: { bufferSize: 64 * 1024 } });
    const session = { port, loader, transport };
    let phase = "connecting to the bootloader";
    try {
      progress(retry ? "Reconnecting at 115200 baud…" : "Connecting to ESP32 bootloader…");
      try {
        await loader.detectChip();
      } catch (error) {
        if (!(error instanceof UnexpectedChipIdError) && !(error instanceof UnexpectedChipMagicError)) throw error;
        return { ...session, board: { chip: "Unrecognized ESP chip", kind: "unsupported", reason: error.message } };
      }
      const supportedChip = Object.values(USB_BOARDS).some((target) => target.chip === loader.chip.CHIP_NAME);
      if (!loader.secureDownloadMode && supportedChip) {
        phase = "starting the flash reader";
        progress("Initializing the flash reader…");
        // The ROM loader may leave the SPI flash uninitialized.
        await loader.chip.postConnect?.(loader);
        await loader.runStub();
        if (!loader.IS_STUB) throw new Error("Lily could not start the flash reader for this board.");
      }
      phase = "identifying the flash";
      const detected = await detectBoard(loader);
      if (detected.kind === "unsupported") return { ...session, board: detected };
      if (!retry && !USB_BOARDS[detected.board_type].xiao && !loader.usesUsbJtagSerial() && !await loader.usesUsbOtg()) {
        phase = "changing the serial speed";
        loader.baudrate = 460800;
        await loader.changeBaud();
      }
      phase = "checking the flash contents";
      return { ...session, board: await probeBoard(loader, progress, detected) };
    } catch (error) {
      if (!isSerialInterruption(error)) {
        await closeBoard(session).catch(() => {});
        throw error;
      }
      if (retry) {
        await closeBoard(session).catch(() => {});
        throw new Error(
          `The USB connection was interrupted while ${phase}. ` +
          "Reconnect with a USB data cable. On a board with BOOT and RESET, hold BOOT, tap RESET, release BOOT, and select the serial port again.",
          { cause: error },
        );
      }
      if (port.readable || port.writable) await transport.disconnect().catch(() => {});
    }
  }
}

export async function closeBoard(session) {
  if (!session || (!session.port.readable && !session.port.writable)) return;
  try {
    await resetBoard(session.transport);
  } finally {
    await session.transport.disconnect();
  }
}

async function resetBoard(transport) {
  await transport.setDTR(false);
  await transport.setRTS(true);
  await new Promise((resolve) => setTimeout(resolve, 150));
  await transport.setRTS(false);
}

function decode(data, flashSize) {
  if (typeof data !== "string" || data.length > flashSize * 2) throw new Error("Invalid firmware segment.");
  return Uint8Array.from(atob(data), (char) => char.charCodeAt(0));
}

export async function validatePackage(pkg, board, mode, modelKey, expectedProfile = modelKey) {
  const boardType = board.board_type ?? DEFAULT_BOARD;
  const target = USB_BOARDS[boardType];
  if (!target || (pkg.board_type ?? DEFAULT_BOARD) !== boardType
    || pkg.chip !== target.chip || pkg.flash_size !== target.flashSize
    || pkg.chip !== board.chip || pkg.flash_size !== board.flash_size || pkg.model_key !== modelKey || !serialPattern.test(pkg.serial_number)) {
    throw new Error("Firmware package does not match the selected model and board.");
  }
  if (mode !== "blank" && (pkg.serial_number !== board.serial_number || pkg.partition_sha256 !== board.partition_sha256)) {
    throw new Error("Firmware package does not match the existing identity and partition layout.");
  }
  const firmwareProfile = pkg.firmware_profile ?? modelKey;
  const revN = ["lily_light", "lily_rgb_light", "lily_sound_light"].includes(firmwareProfile);
  if (revN && boardType !== XIAO_BOARD) throw new Error("Rev N requires the XIAO ESP32-C3.");
  if (firmwareProfile !== expectedProfile || !revN && !["lily_led_strip", "lily_gpio_light", "lily_v2"].includes(firmwareProfile)) {
    throw new Error("Firmware package has an unexpected build profile.");
  }
  const segments = pkg.segments?.slice().sort((a, b) => a.address - b.address) ?? [];
  const allowed = mode === "blank" ? [0, PARTITION_ADDRESS, APP_ADDRESS] : [APP_ADDRESS];
  if (mode === "blank" && segments.some(({ address }) => address === OTA_ADDRESS)) allowed.splice(2, 0, OTA_ADDRESS);
  if (mode === "blank" && revN) allowed.push(0x310000);
  if (mode === "blank" && firmwareProfile === "lily_v2") allowed.push(target.audioFs);
  if (segments.length !== allowed.length || segments.some(({ address }, index) => address !== allowed[index])) {
    throw new Error("Firmware package contains an unexpected flash region.");
  }
  const fileArray = [];
  let layout;
  for (const [index, segment] of segments.entries()) {
    const data = decode(segment.data_base64, target.flashSize);
    const end = segment.address + Math.ceil(data.length / SECTOR_SIZE) * SECTOR_SIZE;
    let limit = mode !== "blank" ? APP_ADDRESS + board.appSize : allowed[index + 1] ?? target.flashSize;
    if (segment.address === 0 && (!hasChipHeader(data, target) || data[2] !== 2)) {
      throw new Error("Factory package requires a DIO bootloader for the selected board.");
    }
    if (segment.address === PARTITION_ADDRESS) {
      layout = partitions(data, target.flashSize);
      if (data.length !== 3072 || !layout.some(({ type, subtype, address }) => type === 0 && subtype === 0x10 && address === APP_ADDRESS)) {
        throw new Error("Factory package contains an unsupported partition table.");
      }
      const padded = new Uint8Array(SECTOR_SIZE).fill(255);
      padded.set(data);
      if (await sha256(padded) !== pkg.partition_sha256) throw new Error("Factory partition table checksum does not match.");
      limit = PARTITION_ADDRESS + SECTOR_SIZE;
    }
    if (segment.address === OTA_ADDRESS) limit = OTA_ADDRESS + OTA_SIZE;
    if (layout && segment.address >= APP_ADDRESS) {
      const partition = layout.find(({ address }) => address === segment.address);
      if (!partition || (segment.address === APP_ADDRESS ? partition.type !== 0 : partition.type !== 1 || partition.subtype !== 0x82 || data.length !== partition.size)) {
        throw new Error("Factory firmware does not match its partition table.");
      }
      limit = partition.address + partition.size;
    }
    if (!data.length || end > limit || await sha256(data) !== segment.sha256) throw new Error("Firmware checksum or flash region validation failed.");
    if (segment.address === APP_ADDRESS && (!hasChipHeader(data, target) || findIdentity(data) !== pkg.serial_number)) {
      throw new Error("Firmware application does not contain the expected Lily identity.");
    }
    fileArray.push({ address: segment.address, data });
  }
  return fileArray;
}

export async function factoryImageMatches(loader, files) {
  // An initialized filesystem can change on first boot. Boot verification
  // independently checks the app starts, including mounting v2 LittleFS.
  for (const { address, data } of files.filter(({ address }) => address <= APP_ADDRESS)) {
    if (await loader.flashMd5sum(address, data.length) !== md5Hex(data)) return false;
  }
  return true;
}

export async function requireReplaceableFlash({ board, loader }) {
  if (board.kind !== "unknown" || board.serial_number) {
    throw new Error("Factory erase is only available for unrecognized boards without a Lily identity.");
  }
  const target = USB_BOARDS[board.board_type];
  const table = await readExact(loader, PARTITION_ADDRESS, SECTOR_SIZE);
  const apps = partitions(table, board.flash_size).filter((entry) => entry.type === 0);
  if (!apps.some(({ address }) => address === APP_ADDRESS)) {
    apps.push({ address: APP_ADDRESS, size: board.flash_size - APP_ADDRESS });
  }
  for (const app of apps) {
    if ((await appIdentities(loader, app, target))?.size) {
      throw new Error("Existing Lily firmware was found on this board. Factory erase is blocked.");
    }
  }
}

export async function eraseFactoryFlash({ board, loader }) {
  if ((await loader.chip.readMac(loader)).toLowerCase() !== board.mac) {
    throw new Error("The USB board changed before the erase.");
  }
  await loader.eraseFlash();
  if (await loader.flashMd5sum(0, board.flash_size) !== erasedMd5(board.flash_size)) {
    throw new Error("The flash erase could not be verified.");
  }
}

export class FactoryResumeConflict extends Error {}

export async function verifyResume(loader, flashSize, files) {
  // Partial writes may be erased or exactly match the prepared image. Any other
  // data means this is a different board or layout and must not be overwritten.
  let address = 0;
  for (const { address: start, data } of files) {
    if (start > address && await loader.flashMd5sum(address, start - address) !== erasedMd5(start - address)) {
      throw new FactoryResumeConflict("The board contains data outside the prepared factory package.");
    }
    const size = Math.ceil(data.length / SECTOR_SIZE) * SECTOR_SIZE;
    const padded = new Uint8Array(size).fill(255);
    padded.set(data);
    const digest = await loader.flashMd5sum(start, size);
    if (digest !== md5Hex(padded) && digest !== erasedMd5(size)) {
      for (let offset = 0; offset < size; offset += 65536) {
        const current = await readExact(loader, start + offset, Math.min(65536, size - offset));
        if (!current.every((byte, index) => byte === 255 || byte === padded[offset + index])) {
          throw new FactoryResumeConflict("The board contains data that differs from the prepared factory package.");
        }
      }
    }
    address = start + size;
  }
  if (address < flashSize && await loader.flashMd5sum(address, flashSize - address) !== erasedMd5(flashSize - address)) {
    throw new FactoryResumeConflict("The board contains data outside the prepared factory package.");
  }
}

export async function writeFirmware(session, fileArray, progress) {
  await session.loader.writeFlash({
    fileArray,
    flashMode: "keep",
    flashFreq: "keep",
    flashSize: "keep",
    eraseAll: false,
    compress: true,
    calculateMD5Hash: md5Hex,
    reportProgress: (index, written, size) => progress(`Writing region ${index + 1} of ${fileArray.length} · ${Math.min(100, Math.round(100 * written / size))}%`),
  });
}

async function readBootIdentity(port, serial, timeoutMs, onListen) {
  if (!port.readable || !port.writable) {
    throw new DOMException("The serial port disconnected.", "NetworkError");
  }
  const reader = port.readable.getReader();
  const writer = port.writable.getWriter();
  const query = new TextEncoder().encode("LILY?\n");
  const decoder = new TextDecoder();
  let buffer = "";
  const reading = (async () => {
    while (true) {
      const { value, done } = await reader.read();
      if (done) return false;
      buffer += decoder.decode(value, { stream: true });
      if (buffer.includes(`Lily identity: serial=${serial}\r`) || buffer.includes(`Lily identity: serial=${serial}\n`)) return true;
      buffer = buffer.slice(-512);
    }
  })();
  reading.catch(() => {});
  let poll;
  let timeout;
  try {
    await onListen?.();
    poll = setInterval(() => {
      if (writer.desiredSize > 0) writer.write(query).catch(() => {});
    }, 300);
    return await Promise.race([reading, new Promise((resolve) => { timeout = setTimeout(() => resolve(false), timeoutMs); })]);
  } finally {
    clearInterval(poll);
    clearTimeout(timeout);
    writer.releaseLock();
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function verifyBoot(session, serial, progress = () => {}) {
  const { port, transport, board, loader } = session;
  const s3Native = board?.board_type === DEFAULT_BOARD && loader?.usesUsbJtagSerial?.();
  const nativeUsb = s3Native || USB_BOARDS[board?.board_type]?.xiao;
  await transport.disconnect();

  const deadline = Date.now() + 35000;
  let reset = true;
  while (Date.now() < deadline) {
    let opened = false;
    try {
      await port.open({ baudRate: 115200 });
      opened = true;
      const onListen = reset ? () => {
        progress("Resetting the board and listening for Lily at 115200 baud…");
        return resetBoard(transport);
      } : undefined;
      reset = false;
      const timeLeft = deadline - Date.now();
      if (await readBootIdentity(port, serial, nativeUsb ? Math.min(8000, timeLeft) : timeLeft, onListen)) {
        progress("Received the expected Lily boot identity.");
        return;
      }
    } catch (error) {
      // The serial interface can disappear or replace its streams during reset.
      if (!isSerialInterruption(error) && error.name !== "InvalidStateError") throw error;
    } finally {
      if (opened) await port.close().catch(() => {});
    }
    if (Date.now() < deadline) {
      progress("Waiting for the USB port to reconnect and report Lily’s identity…");
      await new Promise((resolve) => setTimeout(resolve, 300));
    }
  }
  const recovery = s3Native
    ? "For a previously staged ESP32-S3 package, connect through the board’s USB-to-UART port if available, then resume."
    : "Tap RESET without holding BOOT, then reconnect and resume.";
  throw new Error(`Flash verified, but the expected Lily identity did not appear after reboot. ${recovery}`);
}
