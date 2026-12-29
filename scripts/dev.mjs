// Starts the web app and the cleanup engine together: npm run dev
import { spawn, spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";

const win = process.platform === "win32";
const root = join(import.meta.dirname, "..");
const engineDir = join(root, "engine");
const venv = join(engineDir, ".venv", win ? "Scripts/python.exe" : "bin/python");
const python = existsSync(venv) ? venv : win ? "python" : "python3";

const ready = spawnSync(python, ["-c", "import fastapi, uvicorn, multipart, pyflakes, anthropic, httpx"], { stdio: "ignore" });
if (ready.status !== 0) {
  console.error("The cleanup engine's Python packages are missing. Install them with:\n  pip install -r engine/requirements.txt\n\nTo run only the web app: npm run dev:web");
  process.exit(1);
}

const children = [
  spawn(python, ["-m", "cleanup_agent"], { cwd: engineDir, stdio: "inherit" }),
  spawn(process.execPath, [join(root, "node_modules/next/dist/bin/next"), "dev"], { cwd: root, stdio: "inherit" }),
];

let stopping = false;
function stop(code) {
  if (stopping) return;
  stopping = true;
  for (const c of children) c.kill();
  process.exitCode = code;
}
for (const c of children) {
  c.on("error", (e) => {
    console.error(e.message);
    stop(1);
  });
  c.on("exit", (code) => stop(code ?? 0));
}
process.on("SIGINT", () => stop(0));
process.on("SIGTERM", () => stop(0));
