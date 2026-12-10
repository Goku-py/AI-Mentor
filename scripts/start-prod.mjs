import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { appRoot, resolvePython, runPython } from "./python-runtime.mjs";

const root = appRoot();
const port = process.env.PORT || "5000";
const workers = process.env.GUNICORN_WORKERS || "2";
const env = { ...process.env, FLASK_ENV: "production", PORT: port };
const viteEntry = path.join(root, "node_modules", "vite", "bin", "vite.js");

if (!existsSync(viteEntry)) {
  console.error("Vite is missing. Install Node dependencies with npm install before building for production.");
  process.exit(1);
}

let python;
try {
  python = resolvePython({ requireGunicorn: true });
} catch (error) {
  console.error(error.message);
  process.exit(1);
}

function runNode(args) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, args, { cwd: root, env, stdio: "inherit", windowsHide: true });
    child.once("error", reject);
    child.once("exit", (code) => {
      if (code === 0) resolve();
      else reject(new Error(`Command failed with exit code ${code ?? 1}: node ${args.join(" ")}`));
    });
  });
}

async function main() {
  console.log("Building the frontend...");
  await runNode([viteEntry, "build"]);

  console.log(`Using Python: ${python.command}`);
  console.log("Applying database migrations...");
  const migrationStatus = runPython(python, ["-m", "flask", "--app", "app", "db", "upgrade"], { env });
  if (migrationStatus !== 0) process.exit(migrationStatus);

  console.log(`Starting production API on port ${port} with ${workers} Gunicorn workers.`);
  const server = spawn(
    python.command,
    [...python.args, "-m", "gunicorn", "--bind", `0.0.0.0:${port}`, "--workers", workers,
      "--timeout", "120", "--max-requests", "5000", "--max-requests-jitter", "1000", "app:app"],
    { cwd: root, env, stdio: "inherit", windowsHide: true },
  );

  server.once("error", (error) => {
    console.error(`Could not start Gunicorn: ${error.message}`);
    process.exitCode = 1;
  });
  let shuttingDown = false;
  server.once("exit", (code, signal) => {
    process.exitCode = shuttingDown ? 0 : signal ? 1 : code ?? 1;
  });
  process.once("SIGINT", () => {
    shuttingDown = true;
    server.kill();
  });
  process.once("SIGTERM", () => {
    shuttingDown = true;
    server.kill();
  });
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
