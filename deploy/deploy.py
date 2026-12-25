#!/usr/bin/env python3
"""Repeatable deployment script for 「商址智策 · SitePulse」.

Reads connection settings from deploy/.env.deploy (never committed to git).
Supports:
  python deploy/deploy.py --setup-only   # Init DB schema + prepare remote venv/dirs/nginx snippet
  python deploy/deploy.py                # Full deploy: DB schema + upload backend & frontend dist + pip install + restart services
  python deploy/deploy.py --skip-db      # Skip MySQL schema provisioning
  python deploy/deploy.py --skip-frontend # Deploy backend only
"""

from __future__ import annotations

import argparse
import io
import os
import posixpath
import sys
import tarfile
from pathlib import Path
from typing import Dict

import paramiko
import pymysql

DEPLOY_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DEPLOY_DIR.parent
ENV_FILE = DEPLOY_DIR / ".env.deploy"
SCHEMA_FILE = DEPLOY_DIR / "schema.sql"
SERVICE_FILE = DEPLOY_DIR / "amap-site-agent.service"

REMOTE_BASE = "/opt/amap-site-agent"
REMOTE_BACKEND = f"{REMOTE_BASE}/backend"
REMOTE_FRONTEND_DIST = f"{REMOTE_BASE}/frontend/dist"
REMOTE_VENV = f"{REMOTE_BASE}/venv"
REMOTE_SERVICE = "/etc/systemd/system/amap-site-agent.service"
REMOTE_NGINX_SNIPPET = "/etc/nginx/snippets/amap-site-agent.conf"
REMOTE_NGINX_SITE = "/etc/nginx/sites-enabled/bizenova"
REMOTE_NGINX_SUBPATH_SNIPPET = "/etc/nginx/snippets/sitepulse-subpath.conf"
REMOTE_NGINX_HTTPS_SITE = "/etc/nginx/sites-enabled/new-api"

EXCLUDE_BACKEND_PARTS = {
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
    ".env",
    ".git",
    ".mypy_cache",
}


def load_env(path: Path) -> Dict[str, str]:
    if not path.exists():
        raise FileNotFoundError(f"Missing deployment env file: {path}")
    data: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        data[key.strip()] = val.strip()
    return data


def init_mysql_schema(env: Dict[str, str]) -> None:
    print(f"[DB] Connecting to {env['DB_HOST']}:{env['DB_PORT']} as {env['DB_USER']} ...")
    conn = pymysql.connect(
        host=env["DB_HOST"],
        port=int(env["DB_PORT"]),
        user=env["DB_USER"],
        password=env["DB_PASSWORD"],
        charset="utf8mb4",
        connect_timeout=15,
        autocommit=True,
    )
    sql_text = SCHEMA_FILE.read_text(encoding="utf-8")
    # Split on semicolons outside comments
    statements = []
    buf = []
    for line in sql_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buf.append(line)
        if stripped.endswith(";"):
            statements.append("\n".join(buf).rstrip(";").strip())
            buf = []
    if buf:
        rem = "\n".join(buf).strip()
        if rem:
            statements.append(rem)

    try:
        with conn.cursor() as cur:
            for stmt in statements:
                cur.execute(stmt)
            cur.execute(f"USE `{env.get('DB_NAME', 'amap_site_agent')}`")
            cur.execute("SHOW TABLES")
            tables = [row[0] for row in cur.fetchall()]
            print(f"[DB] Schema applied successfully. Tables: {tables}")
    finally:
        conn.close()


def open_ssh(env: Dict[str, str]) -> paramiko.SSHClient:
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(
        env["SERVER_HOST"],
        port=int(env.get("SERVER_PORT", "22")),
        username=env["SERVER_USER"],
        password=env["SERVER_PASSWORD"],
        allow_agent=False,
        look_for_keys=False,
        timeout=20,
    )
    return ssh


def run_remote(ssh: paramiko.SSHClient, cmd: str, check: bool = True, timeout: int = 300) -> str:
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    exit_code = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", "replace").strip()
    err = stderr.read().decode("utf-8", "replace").strip()
    if exit_code != 0 and check:
        raise RuntimeError(f"Remote command failed ({exit_code}): {cmd}\nSTDOUT:\n{out}\nSTDERR:\n{err}")
    return out


def build_tar_bytes(src_dir: Path, exclude_parts: set[str]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for item in sorted(src_dir.rglob("*")):
            rel = item.relative_to(src_dir)
            if any(part in exclude_parts for part in rel.parts):
                continue
            tf.add(item, arcname=rel.as_posix())
    return buf.getvalue()


def upload_bytes(sftp: paramiko.SFTPClient, data: bytes, remote_path: str) -> None:
    with sftp.open(remote_path, "wb") as f:
        f.write(data)


def render_nginx_snippet(amap_security_code: str) -> str:
    code = amap_security_code.strip()
    jscode_directive = f'        set $args "$args&jscode={code}";\n' if code else ""
    return f"""# 「商址智策 · SitePulse」 Nginx Location Snippet
# Included inside server_name 124.71.228.195 before bizenova-locations.conf
# Preserves all existing subpaths (/lib/, /ai-products/, /ict-dashboard/, /dsh/, /vsp/, /api/v1/).

    # FastAPI Backend (/api/* except /api/v1/* which stays on bizenova)
    location /api/ {{
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Connection "";

        # SSE streaming support (/api/analyze/stream)
        proxy_buffering off;
        proxy_cache off;
        chunked_transfer_encoding on;
        proxy_connect_timeout 15s;
        proxy_send_timeout 180s;
        proxy_read_timeout 180s;
    }}

    # Silence Amap telemetry nosniff warning
    location = /_AMapService/v3/log/init {{
        default_type application/javascript;
        return 200 "";
    }}

    # Amap JS API 2.0 Security Proxy (keeps securityJsCode server-side)
    location ^~ /_AMapService/v4/map/styles {{
{jscode_directive}        proxy_pass https://webapi.amap.com/v4/map/styles;
        proxy_ssl_server_name on;
    }}

    location ^~ /_AMapService/v3/vectormap {{
{jscode_directive}        proxy_pass https://fmap01.amap.com/v3/vectormap;
        proxy_ssl_server_name on;
    }}

    location ^~ /_AMapService/ {{
{jscode_directive}        proxy_pass https://restapi.amap.com/;
        proxy_ssl_server_name on;
    }}

    # Vite built assets (^~ takes precedence over regex static rule in bizenova-locations.conf)
    location ^~ /assets/ {{
        alias {REMOTE_FRONTEND_DIST}/assets/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }}

    location = /favicon.svg {{
        root {REMOTE_FRONTEND_DIST};
    }}

    location = /favicon.ico {{
        root {REMOTE_FRONTEND_DIST};
    }}

    # Frontend SPA entry
    location / {{
        root {REMOTE_FRONTEND_DIST};
        index index.html;
        try_files $uri $uri/ /index.html;
    }}
"""


def render_nginx_subpath_snippet(amap_security_code: str) -> str:
    code = amap_security_code.strip()
    jscode_directive = f'    set $args "$args&jscode={code}";\n' if code else ""
    return f"""# 「商址智策 · SitePulse」 Subpath Nginx Snippet (/sitepulse/ on https://tju203.top)
# Preserves New API (/), /takeout/, /nyc-taxi-atlas/, /lib/, /ai-products/, etc.

location = /sitepulse {{
    return 301 /sitepulse/;
}}

# FastAPI Backend (/sitepulse/api/* -> http://127.0.0.1:8000/api/*) with SSE support
location ^~ /sitepulse/api/ {{
    proxy_pass http://127.0.0.1:8000/api/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Connection "";

    # Required for SSE (/sitepulse/api/analyze/stream)
    proxy_buffering off;
    proxy_cache off;
    chunked_transfer_encoding on;
    proxy_connect_timeout 15s;
    proxy_send_timeout 180s;
    proxy_read_timeout 180s;
}}

# Silence Amap telemetry nosniff warning
location = /sitepulse/_AMapService/v3/log/init {{
    default_type application/javascript;
    return 200 "";
}}

# Amap JS API 2.0 Security Proxy (dedicated to SitePulse's AMAP_SECURITY_JS_CODE)
location ^~ /sitepulse/_AMapService/v4/map/styles {{
{jscode_directive}    proxy_pass https://webapi.amap.com/v4/map/styles;
    proxy_ssl_server_name on;
}}

location ^~ /sitepulse/_AMapService/v3/vectormap {{
{jscode_directive}    proxy_pass https://fmap01.amap.com/v3/vectormap;
    proxy_ssl_server_name on;
}}

location ^~ /sitepulse/_AMapService/ {{
{jscode_directive}    proxy_pass https://restapi.amap.com/;
    proxy_ssl_server_name on;
}}

# Vite hashed static assets (^~ overrides regex static rules)
location ^~ /sitepulse/assets/ {{
    alias {REMOTE_FRONTEND_DIST}/assets/;
    expires 30d;
    add_header Cache-Control "public, immutable";
}}

location = /sitepulse/index.html {{
    alias {REMOTE_FRONTEND_DIST}/index.html;
    add_header Cache-Control "no-cache, no-store, must-revalidate" always;
}}

# Frontend SPA entry
location ^~ /sitepulse/ {{
    alias {REMOTE_FRONTEND_DIST}/;
    index index.html;
    add_header Cache-Control "no-cache" always;
    try_files $uri $uri/ /sitepulse/index.html;
}}
"""


def sync_remote_backend_env(ssh: paramiko.SSHClient, sftp: paramiko.SFTPClient, env: Dict[str, str]) -> None:
    remote_env_path = f"{REMOTE_BACKEND}/.env"
    existing: Dict[str, str] = {}
    try:
        with sftp.open(remote_env_path, "r") as f:
            for raw in f.read().decode("utf-8", "replace").splitlines():
                line = raw.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    existing[k.strip()] = v.strip()
    except IOError:
        pass

    # Merge DB config from .env.deploy + optional runtime keys (preserve existing non-empty values)
    merged = dict(existing)
    merged["DB_HOST"] = env["DB_HOST"]
    merged["DB_PORT"] = str(env.get("DB_PORT", "29699"))
    merged["DB_USER"] = env["DB_USER"]
    merged["DB_PASSWORD"] = env["DB_PASSWORD"]
    merged["DB_NAME"] = env.get("DB_NAME", "amap_site_agent")
    merged.setdefault("AMAP_SECURITY_PROXY", "/_AMapService")
    merged.setdefault("AMAP_CACHE_TTL_SECONDS", "86400")
    merged.setdefault("APP_ENV", "production")
    merged.setdefault("CORS_ORIGINS", "*")

    for opt_key in ("AMAP_WEB_KEY", "AMAP_JS_KEY", "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        if env.get(opt_key):
            merged[opt_key] = env[opt_key]
        else:
            merged.setdefault(opt_key, "")

    lines = [f"{k}={v}" for k, v in merged.items()]
    upload_bytes(sftp, ("\n".join(lines) + "\n").encode("utf-8"), remote_env_path)
    run_remote(ssh, f"chmod 600 {remote_env_path}")
    print(f"[ENV] Synced {remote_env_path} (chmod 600).")


def ensure_nginx_wired(ssh: paramiko.SSHClient, sftp: paramiko.SFTPClient, env: Dict[str, str]) -> None:
    snippet_content = render_nginx_snippet(env.get("AMAP_SECURITY_JS_CODE", ""))
    upload_bytes(sftp, snippet_content.encode("utf-8"), REMOTE_NGINX_SNIPPET)
    print(f"[NGINX] Uploaded {REMOTE_NGINX_SNIPPET}")

    # Wire snippet into bizenova's IP server block (before bizenova-locations.conf), idempotently
    wire_py = f"""
from pathlib import Path
p = Path({REMOTE_NGINX_SITE!r})
text = p.read_text(encoding='utf-8')
inc = '    include {REMOTE_NGINX_SNIPPET};'
if inc not in text:
    target = '    include /etc/nginx/snippets/bizenova-locations.conf;'
    assert target in text, 'Expected bizenova-locations.conf include not found'
    bak = Path('/etc/nginx/sites-available/bizenova.bak-before-sitepulse')
    if not bak.exists():
        bak.write_text(text, encoding='utf-8')
    text = text.replace(target, inc + '\\n' + target, 1)
    p.write_text(text, encoding='utf-8')
    print('WIRED')
else:
    print('ALREADY_WIRED')
"""
    res = run_remote(ssh, f"python3 - <<'PY'\n{wire_py}\nPY")
    print(f"[NGINX] Site wiring (bizenova): {res}")

    # Upload & wire subpath snippet into https://tju203.top (/etc/nginx/sites-enabled/new-api)
    subpath_content = render_nginx_subpath_snippet(env.get("AMAP_SECURITY_JS_CODE", ""))
    upload_bytes(sftp, subpath_content.encode("utf-8"), REMOTE_NGINX_SUBPATH_SNIPPET)
    print(f"[NGINX] Uploaded {REMOTE_NGINX_SUBPATH_SNIPPET}")

    wire_https_py = f"""
from pathlib import Path
p = Path({REMOTE_NGINX_HTTPS_SITE!r})
if p.exists():
    text = p.read_text(encoding='utf-8')
    inc = '    include {REMOTE_NGINX_SUBPATH_SNIPPET};'
    if inc not in text:
        target = '    include /etc/nginx/snippets/takeout-demo.conf;'
        assert target in text, 'Expected takeout-demo.conf include not found'
        bak = Path('/etc/nginx/sites-available/new-api.bak-before-sitepulse')
        if not bak.exists():
            bak.write_text(text, encoding='utf-8')
        text = text.replace(target, target + '\\n' + inc, 1)
        p.write_text(text, encoding='utf-8')
        print('WIRED')
    else:
        print('ALREADY_WIRED')
else:
    print('SKIPPED_NO_FILE')
"""
    res_https = run_remote(ssh, f"python3 - <<'PY'\n{wire_https_py}\nPY")
    print(f"[NGINX] Site wiring (tju203.top HTTPS): {res_https}")

    run_remote(ssh, "nginx -t && systemctl reload nginx")
    print("[NGINX] Config test passed & reloaded.")


def prepare_runtime(ssh: paramiko.SSHClient, sftp: paramiko.SFTPClient, env: Dict[str, str]) -> None:
    print("[SERVER] Preparing directories & Python venv ...")
    run_remote(
        ssh,
        f"mkdir -p {REMOTE_BACKEND} {REMOTE_FRONTEND_DIST} && "
        f"(test -x {REMOTE_VENV}/bin/python || python3 -m venv {REMOTE_VENV})",
    )
    upload_bytes(sftp, SERVICE_FILE.read_bytes(), REMOTE_SERVICE)
    run_remote(ssh, "systemctl daemon-reload && systemctl enable amap-site-agent")
    print(f"[SYSTEMD] Installed and enabled {REMOTE_SERVICE}")
    ensure_nginx_wired(ssh, sftp, env)


def deploy_app(ssh: paramiko.SSHClient, sftp: paramiko.SFTPClient, env: Dict[str, str], skip_frontend: bool) -> None:
    backend_dir = PROJECT_ROOT / "backend"
    if not backend_dir.exists():
        raise FileNotFoundError(f"Backend directory not found: {backend_dir}")

    print("[UPLOAD] Packaging and uploading backend/ ...")
    tar_data = build_tar_bytes(backend_dir, EXCLUDE_BACKEND_PARTS)
    remote_tar = "/tmp/sitepulse-backend.tar.gz"
    upload_bytes(sftp, tar_data, remote_tar)
    run_remote(
        ssh,
        f"tar -xzf {remote_tar} -C {REMOTE_BACKEND} && rm -f {remote_tar}",
    )

    sync_remote_backend_env(ssh, sftp, env)

    print("[PIP] Installing Python dependencies into venv ...", flush=True)
    run_remote(
        ssh,
        f"{REMOTE_VENV}/bin/pip install -r {REMOTE_BACKEND}/requirements.txt "
        f"-i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn -q",
        timeout=300,
    )

    if not skip_frontend:
        dist_dir = PROJECT_ROOT / "frontend" / "dist"
        if not dist_dir.exists() or not (dist_dir / "index.html").exists():
            raise FileNotFoundError(
                f"Built frontend not found at {dist_dir}. Run `npm run build` in frontend/ first."
            )
        print("[UPLOAD] Packaging and uploading frontend/dist/ ...")
        fe_tar = build_tar_bytes(dist_dir, set())
        remote_fe_tar = "/tmp/sitepulse-frontend.tar.gz"
        upload_bytes(sftp, fe_tar, remote_fe_tar)
        run_remote(
            ssh,
            f"rm -rf {REMOTE_FRONTEND_DIST}/* && tar -xzf {remote_fe_tar} -C {REMOTE_FRONTEND_DIST} && rm -f {remote_fe_tar}",
        )

    print("[SERVICE] Restarting amap-site-agent and reloading nginx ...")
    run_remote(ssh, "systemctl restart amap-site-agent && sleep 2 && systemctl is-active amap-site-agent")
    run_remote(ssh, "nginx -t && systemctl reload nginx")

    health = run_remote(ssh, "curl -fsS http://127.0.0.1:8000/api/health")
    print(f"[VERIFY] Local backend health: {health}")
    pub_health = run_remote(ssh, f"curl -fsS http://127.0.0.1:80/api/health")
    print(f"[VERIFY] Nginx proxy health: {pub_health}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy 「商址智策 · SitePulse」")
    parser.add_argument("--setup-only", action="store_true", help="Provision DB + remote runtime/Nginx without deploying app code")
    parser.add_argument("--skip-db", action="store_true", help="Skip MySQL schema initialization")
    parser.add_argument("--skip-frontend", action="store_true", help="Skip uploading frontend/dist")
    args = parser.parse_args()

    env = load_env(ENV_FILE)
    if not args.skip_db:
        init_mysql_schema(env)

    ssh = open_ssh(env)
    try:
        sftp = ssh.open_sftp()
        try:
            prepare_runtime(ssh, sftp, env)
            if not args.setup_only:
                deploy_app(ssh, sftp, env, skip_frontend=args.skip_frontend)
        finally:
            sftp.close()
    finally:
        ssh.close()

    print("[DONE] Deployment step completed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
