// Which Python runs the API for tests and scripts: $PYTHON if set, else the repo's .venv if it
// exists (local development), else plain "python" (CI installs into the runner's Python).
// Commands using it run from the repo root, so the .venv path is relative to that.
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

const venv = process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";
const root = fileURLToPath(new URL("../../", import.meta.url));

export const py = process.env.PYTHON || (existsSync(root + venv) ? venv : "python");
