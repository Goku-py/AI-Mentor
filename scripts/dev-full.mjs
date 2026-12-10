import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { appRoot, resolvePython, runPython } from "./python-runtime.mjs";

const root = appRoot();
const apiPort = process.env.PORT || "5000";
const vitePort = process.env.VITE_PORT || "5173";

let python;
try {
  python = resolvePython();
} catch (error) {
  console.error(error.message);
  process.exit(1);
}

const env = {
  ...process.env,
  FLASK_ENV: "development",
  PORT: apiPort,
  DATABASE_URL: process.env.DATABASE_URL || "sqlite:///app.db",
  DATABASE_URL_UNPOOLED: process.env.DATABASE_URL_UNPOOLED || "",
  VITE_PROXY_TARGET: process.env.VITE_PROXY_TARGET || `http://127.0.0.1:${apiPort}`,
};

console.log(`Using Python: ${python.command}`);
console.log("Applying database migrations...");
const migrationStatus = runPython(python, ["-m", "flask", "--app", "app", "db", "upgrade"], { env });
if (migrationStatus !== 0) process.exit(migrationStatus);

const viteEntry = path.join(root, "node_modules", "vite", "bin", "vite.js");
if (!existsSync(viteEntry)) {
  console.error("Vite is missing. Run npm install first.");
  process.exit(1);
}

console.log(`Starting Flask API on http://127.0.0.1:${apiPort}`);
console.log(`Starting Vite on http://127.0.0.1:${vitePort}`);
const children = [
  spawn(python.command, [...python.args, "-m", "flask", "--app", "app", "run", "--host", "127.0.0.1", "--port", apiPort, "--no-reload"], {
    cwd: root,
    env,
    stdio: "inherit",
    windowsHide: true,
  }),
  spawn(process.execPath, [viteEntry, "--host", "127.0.0.1", "--port", vitePort, "--strictPort"], {
    cwd: root,
    env,
    stdio: "inherit",
    windowsHide: true,
  }),
];

let stopping = false;
function stopAll(exitCode = 0) {
  if (stopping) return;
  stopping = true;
  for (const child of children) {
    if (child.exitCode === null && !child.killed) child.kill();
  }
  process.exitCode = exitCode;
}

for (const child of children) {
  child.on("error", (error) => {
    console.error(`Could not start a development process: ${error.message}`);
    stopAll(1);
  });
  child.on("exit", (code, signal) => {
    if (!stopping) {
      console.error(`A development process stopped (${signal || `exit ${code}`}); stopping both services.`);
      stopAll(code || 1);
    }
  });
}

process.once("SIGINT", () => stopAll(0));
process.once("SIGTERM", () => stopAll(0));
