import crypto from "node:crypto";
import { chmodSync, mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

export const VALID_AUTO_CAPTURE_MODES = Object.freeze(["ask", "always", "never"]);

const MODE_LABELS = Object.freeze({
  ask: "Ask before capturing a demo after opening a PR",
  always: "Always capture a demo automatically for visual PRs",
  never: "Never automatically offer or capture PR demos",
});

const UNSET_LABEL = "Not set (defaults to asking on visual PRs)";

/**
 * Resolve the config directory for open-capture local preferences.
 * Can be overridden with OPEN_CAPTURE_CONFIG_DIR for isolated tests or custom setups.
 */
export function getConfigDir() {
  const override = process.env.OPEN_CAPTURE_CONFIG_DIR;
  if (override && override.trim().length > 0) {
    return path.resolve(override.trim());
  }
  return path.join(os.homedir(), ".config", "open-capture");
}

/**
 * Resolve the full path to preferences.json.
 */
export function getConfigPath() {
  return path.join(getConfigDir(), "preferences.json");
}

function readPreferencesObject(configPath) {
  try {
    const raw = readFileSync(configPath, "utf8");
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed;
    }
    return {};
  } catch (err) {
    if (err && (err.code === "ENOENT" || err.name === "SyntaxError")) {
      return {};
    }
    throw err;
  }
}

function formatModeResult(mode, configPath) {
  const normalized = VALID_AUTO_CAPTURE_MODES.includes(mode) ? mode : null;
  return {
    auto_capture: normalized,
    label: normalized ? MODE_LABELS[normalized] : UNSET_LABEL,
    config_path: configPath,
  };
}

/**
 * Read the local auto-capture preference.
 * @returns {{ auto_capture: "ask" | "always" | "never" | null, label: string, config_path: string }}
 */
export function getAutoCapture() {
  const configPath = getConfigPath();
  const prefs = readPreferencesObject(configPath);
  return formatModeResult(prefs.auto_capture ?? null, configPath);
}

/**
 * Atomically update the local auto-capture preference.
 * @param {"ask" | "always" | "never" | null} mode
 * @returns {{ auto_capture: "ask" | "always" | "never" | null, label: string, config_path: string }}
 */
export function setAutoCapture(mode) {
  if (mode !== null && !VALID_AUTO_CAPTURE_MODES.includes(mode)) {
    throw new Error(
      `Invalid auto_capture mode "${String(mode)}". Expected one of: ${VALID_AUTO_CAPTURE_MODES.join(", ")}, or null to reset.`
    );
  }

  const configDir = getConfigDir();
  const configPath = getConfigPath();
  mkdirSync(configDir, { recursive: true, mode: 0o700 });
  try {
    chmodSync(configDir, 0o700);
  } catch {
    // best-effort tightening for pre-existing directories
  }

  const existing = readPreferencesObject(configPath);
  const updated = {
    ...existing,
    auto_capture: mode,
    updated_at: new Date().toISOString(),
  };

  const tmpPath = path.join(
    configDir,
    `.preferences.${process.pid}.${Date.now()}.${crypto.randomBytes(8).toString("hex")}.tmp`
  );
  try {
    writeFileSync(tmpPath, `${JSON.stringify(updated, null, 2)}\n`, {
      encoding: "utf8",
      mode: 0o600,
      flag: "wx",
    });
    renameSync(tmpPath, configPath);
  } catch (err) {
    try {
      unlinkSync(tmpPath);
    } catch {
      // ignore cleanup errors
    }
    throw err;
  }

  return formatModeResult(mode, configPath);
}
