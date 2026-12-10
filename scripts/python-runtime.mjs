import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = path.dirname(path.dirname(fileURLToPath(import.meta.url)));

function canRunPython(command, args, requireGunicorn) {
  const imports = requireGunicorn ? "import flask, dotenv, gunicorn" : "import flask, dotenv";
  const result = spawnSync(command, [...args, "-c", imports], {
    cwd: repoRoot,
    env: process.env,
    stdio: "ignore",
    windowsHide: true,
  });
  return !result.error && result.status === 0;
}

export function resolvePython({ requireGunicorn = false } = {}) {
  const candidates = [];
  if (process.env.PYTHON_BIN?.trim()) {
    candidates.push({ command: process.env.PYTHON_BIN.trim(), args: [], configured: true });
  }

  const venvScripts = process.platform === "win32" ? "Scripts/python.exe" : "bin/python";
  for (const folder of [".venv", ".venv311"]) {
    const candidate = path.join(repoRoot, folder, venvScripts);
    if (existsSync(candidate)) candidates.push({ command: candidate, args: [] });
  }

  if (process.platform === "win32") {
    candidates.push({ command: "python", args: [] }, { command: "py", args: [] });
  } else {
    candidates.push({ command: "python3", args: [] }, { command: "python", args: [] });
  }

  for (const candidate of candidates) {
    if (canRunPython(candidate.command, candidate.args, requireGunicorn)) {
      return candidate;
    }
  }

  const required = requireGunicorn ? "Flask, python-dotenv, and Gunicorn" : "Flask and python-dotenv";
  const configured = process.env.PYTHON_BIN ? ` PYTHON_BIN was set to '${process.env.PYTHON_BIN}'.` : "";
  throw new Error(
    `No usable Python interpreter with ${required} was found.${configured} ` +
      "Install project requirements in a virtual environment, or set PYTHON_BIN to that environment's Python executable.",
  );
}

export function runPython(python, args, options = {}) {
  const result = spawnSync(python.command, [...python.args, ...args], {
    cwd: repoRoot,
    env: process.env,
    stdio: "inherit",
    windowsHide: true,
    ...options,
  });
  if (result.error) throw result.error;
  return result.status ?? 1;
}

export function appRoot() {
  return repoRoot;
}
