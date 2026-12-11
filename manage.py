"""Cross-platform entry point. Run `python manage.py --help` from any directory."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import venv

ROOT = Path(__file__).resolve().parent
MIN_PYTHON = (3, 13)
MIN_NODE = (22, 12)


def ensure_env_file(template, target, required):
    """Create local configuration from its example and fill missing example keys."""
    template_text = template.read_text(encoding="utf-8")
    defaults = {}
    for line in template_text.splitlines():
        match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if match:
            defaults[match.group(1)] = match.group(2)
    if not target.exists():
        target.write_text(template_text, encoding="utf-8")
    else:
        current = target.read_text(encoding="utf-8")
        present = {match.group(1) for line in current.splitlines()
                   if (match := re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line))}
        missing = [f"{key}={value}" for key, value in defaults.items() if key not in present]
        if missing:
            separator = "" if not current or current.endswith(("\n", "\r")) else "\n"
            target.write_text(current + separator + "\n" + "\n".join(missing) + "\n", encoding="utf-8")

    values = {}
    for line in target.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if match:
            values[match.group(1)] = match.group(2)
    missing = [key for key in required if not values.get(key, "").strip()]
    if missing:
        raise ValueError(f"{target.relative_to(ROOT)}: valores obrigatórios vazios: {', '.join(missing)}")
    return values


def validate_env_files():
    api_values = ensure_env_file(ROOT / ".env.example", ROOT / ".env",
                                 ("APP_ENV", "DEMO_MODE", "SESSION_HOURS", "CORS_ORIGINS"))
    ensure_env_file(ROOT / "front/.env.example", ROOT / "front/.env",
                    ("VITE_API_URL", "API_PROXY_TARGET", "VITE_DEMO_MODE"))
    if api_values["APP_ENV"].strip("'\" ") not in ("development", "test", "production"):
        raise ValueError(".env: APP_ENV deve ser development, test ou production.")
    if api_values["DEMO_MODE"].strip("'\" ").lower() not in ("true", "false", "1", "0", "yes", "no", "on", "off"):
        raise ValueError(".env: DEMO_MODE deve ser true ou false.")
    try:
        hours = int(api_values["SESSION_HOURS"].strip("'\" "))
        origins = json.loads(api_values["CORS_ORIGINS"])
    except (ValueError, json.JSONDecodeError):
        raise ValueError(".env: SESSION_HOURS deve ser inteiro e CORS_ORIGINS deve ser uma lista JSON.") from None
    if not 1 <= hours <= 720:
        raise ValueError(".env: SESSION_HOURS deve estar entre 1 e 720.")
    if not isinstance(origins, list) or not all(isinstance(origin, str) for origin in origins):
        raise ValueError(".env: CORS_ORIGINS deve ser uma lista JSON de URLs.")


def check_python():
    if sys.version_info[:2] < MIN_PYTHON:
        raise RuntimeError(f"Python 3.13 ou superior é necessário (encontrado {sys.version.split()[0]}).")


def check_node(node):
    result = subprocess.run([node, "--version"], check=True, capture_output=True, text=True)
    match = re.search(r"v?(\d+)\.(\d+)", result.stdout.strip())
    if not match or tuple(map(int, match.groups())) < MIN_NODE:
        version = result.stdout.strip() or "versão desconhecida"
        raise RuntimeError(f"Node.js 22.12 ou superior é necessário (encontrado {version}).")


def python_path():
    return ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def run(command):
    return subprocess.run([str(arg) for arg in command], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description="Leafa: setup, local API/frontend and Docker API/PostgreSQL.")
    parser.add_argument("command", choices=["setup", "local", "docker-up", "docker-down", "docker-logs"])
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--front-port", type=int, default=5173)
    parser.add_argument("--api-only", action="store_true", help="Install/run only the API (setup/local).")
    parser.add_argument("--seed", action="store_true", help="Create demo accounts using DEMO_PASSWORD (requires DEMO_MODE=true).")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if not 1 <= args.front_port <= 65535:
        parser.error("front-port must be between 1 and 65535")
    if args.api_only and args.command not in ("setup", "local"):
        parser.error("--api-only is supported only by setup/local")
    if args.seed and args.command != "local":
        parser.error("--seed is supported only by local; see Docker/Render guide for explicit seeding")
    if args.command == "setup":
        try:
            check_python()
            validate_env_files()
        except (RuntimeError, ValueError) as exc:
            parser.error(str(exc))
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not args.api_only and not npm:
            parser.error("Node.js 22.12+ e npm são necessários. Instale-os ou use setup --api-only.")
        if not args.api_only:
            node = shutil.which("node.exe" if os.name == "nt" else "node")
            if not node:
                parser.error("Node.js 22.12+ não encontrado no PATH. Instale-o ou use setup --api-only.")
            try:
                check_node(node)
            except (RuntimeError, subprocess.CalledProcessError) as exc:
                parser.error(str(exc))
        if not python_path().exists():
            venv.EnvBuilder(with_pip=True).create(ROOT / ".venv")
        run([python_path(), "-m", "pip", "install", "-r", ROOT / "api/requirements-dev.txt"])
        run([python_path(), "-c", "from app.core.config import get_settings; get_settings()"])
        if not args.api_only:
            run([npm, "ci", "--prefix", ROOT / "front"])
        return
    if args.command.startswith("docker-"):
        if not shutil.which("docker"):
            parser.error("Docker with Compose is required. Install it and start its engine first.")
        command = {"docker-up": ["up", "--build", "-d", "--wait"], "docker-down": ["down"], "docker-logs": ["logs", "--follow", "--tail", "100"]}[args.command]
        print("Partial Docker environment: API + PostgreSQL; frontend container is pending.", flush=True)
        run(["docker", "compose", "--file", ROOT / "compose.yaml", *command])
        return
    if not python_path().exists():
        parser.error("Run python manage.py setup first.")
    ports = [args.port] if args.api_only else [args.port, args.front_port]
    if len(set(ports)) != len(ports):
        parser.error("API and frontend must use different ports.")
    for port in ports:
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                parser.error(f"Port {port} is unavailable.")
    vite = ROOT / "front/node_modules/vite/bin/vite.js"
    node = shutil.which("node")
    if not args.api_only and (not node or not vite.exists()):
        parser.error("Frontend dependencies are missing. Run python manage.py setup, or local --api-only.")
    print(f"API http://127.0.0.1:{args.port} | docs /docs | logs in this terminal. Ctrl+C stops all processes.", flush=True)
    if not args.api_only:
        print(f"Frontend http://127.0.0.1:{args.front_port}", flush=True)
    command = [str(python_path()), "-m", "app.scripts.start", "--host", "127.0.0.1", "--port", str(args.port), *(["--seed"] if args.seed else [])]
    command.insert(command.index("--host"), "--seed-units")
    if os.name == "nt":
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    children = []
    return_code = 0
    try:
        children.append(subprocess.Popen(command, cwd=ROOT, **options))
        if not args.api_only:
            env = os.environ | {"API_PROXY_TARGET": f"http://127.0.0.1:{args.port}"}
            children.append(subprocess.Popen([node, str(vite), "--host", "127.0.0.1", "--port", str(args.front_port), "--strictPort"], cwd=ROOT / "front", env=env, **options))
        while all(child.poll() is None for child in children):
            time.sleep(0.2)
        return_code = next(child.returncode for child in children if child.poll() is not None)
    except KeyboardInterrupt:
        return_code = 130
    finally:
        for child in children:
            if child.poll() is None:
                try:
                    if os.name == "nt":
                        child.send_signal(signal.CTRL_BREAK_EVENT)
                    else:
                        os.killpg(child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        for child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"], check=False, capture_output=True)
                else:
                    os.killpg(child.pid, signal.SIGKILL)
                child.wait()
    sys.exit(return_code)


if __name__ == "__main__":
    # The child reads this to import app from api/ without relying on shell syntax.
    os.environ["PYTHONPATH"] = str(ROOT / "api") + os.pathsep + os.environ.get("PYTHONPATH", "")
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
    except KeyboardInterrupt:
        sys.exit(130)
