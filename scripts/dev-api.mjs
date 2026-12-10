import { spawn } from "node:child_process";
import { appRoot, resolvePython, runPython } from "./python-runtime.mjs";

const root = appRoot();
const port = process.env.PORT || "5000";
const python = resolvePython();
const env = {
  ...process.env,
  FLASK_ENV: "development",
  PORT: port,
  DATABASE_URL: process.env.DATABASE_URL || "sqlite:///app.db",
  DATABASE_URL_UNPOOLED: process.env.DATABASE_URL_UNPOOLED || "",
};

console.log(`Using Python: ${python.command}`);
console.log("Applying database migrations...");
const migrationStatus = runPython(python, ["-m", "flask", "--app", "app", "db", "upgrade"], { env });
if (migrationStatus !== 0) process.exit(migrationStatus);

const server = spawn(
  python.command,
  [...python.args, "-m", "flask", "--app", "app", "run", "--host", "127.0.0.1", "--port", port, "--no-reload"],
  { cwd: root, env, stdio: "inherit", windowsHide: true },
);

let shuttingDown = false;
server.on("error", (error) => {
  console.error(`Could not start Flask: ${error.message}`);
  process.exitCode = 1;
});
server.on("exit", (code, signal) => {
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
