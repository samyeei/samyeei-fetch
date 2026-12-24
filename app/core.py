import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path

import httpx

HOME = Path(os.environ.get("HOME", "/data"))
BOOKS = Path("/books")
ROOT = Path("/library")
Q = HOME / "queue"
BASE = os.getenv("TRANSMISSION_LIBRARY_DIR", "").rstrip("/")
APP = Path("/jav")
NODE = "node"
API = os.getenv("AI_BASE_URL", "").rstrip("/") + "/chat/completions"
URL = os.getenv("TRANSMISSION_URL", "")
AV = os.getenv("ENABLE_MISSAV", "false").lower() == "true"
config = dict(
    token=os.getenv("BOT_TOKEN", ""),
    owner=int(os.getenv("TELEGRAM_USER_ID") or 0),
    key=os.getenv("AI_API_KEY", ""),
    model=os.getenv("AI_MODEL", ""),
    transmission=(
        os.getenv("TRANSMISSION_USERNAME", ""),
        os.getenv("TRANSMISSION_PASSWORD", ""),
    ),
)


def child_env():
    return {
        k: os.environ[k]
        for k in (
            "HOME",
            "PATH",
            "LANG",
            "ZLIB_DOMAIN",
            "NODE_ENV",
            "JAVBUS_SKIP_PROBE",
        )
        if k in os.environ
    }


def event(**kwargs):
    print(
        json.dumps(
            {
                k: v
                for k, v in kwargs.items()
                if k in ("stage", "reason", "error", "http")
            }
        ),
        flush=True,
    )


def zlogin():
    email = os.getenv("ZLIB_EMAIL")
    password = os.getenv("ZLIB_PASSWORD")
    session = HOME / ".config/zlib/session.json"
    if not session.exists() and email and password:
        if not os.getenv("ZLIB_DOMAIN"):
            raise ValueError("ZLIB_DOMAIN required")
        try:
            subprocess.run(
                ["zlib", "login", "--email", email, "--password", password],
                env=child_env(),
                capture_output=True,
                timeout=90,
                check=True,
            )
        except subprocess.SubprocessError:
            event(stage="zlib-login-failed")
    return session.is_file()


def save(p, d):
    t = p.with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")
    t.replace(p)


def load(p, default):
    return json.loads(p.read_bytes()) if p.exists() else default


def rpc(method, args=None):
    with httpx.Client(
        auth=config["transmission"] if any(config["transmission"]) else None,
        trust_env=False,
        timeout=12,
    ) as client:
        for _ in range(2):
            r = client.post(URL, json={"method": method, "arguments": args or {}})
            if r.status_code == 409:
                client.headers["X-Transmission-Session-Id"] = r.headers[
                    "X-Transmission-Session-Id"
                ]
                continue
            r.raise_for_status()
            if r.json().get("result") != "success":
                break
            return r.json()["arguments"]
    raise RuntimeError("RPC error")


def normalize(code):
    s = unicodedata.normalize("NFKC", code).strip().upper()
    s = re.sub(r"[\s_]+", "-", s)
    s = re.sub(r"^([A-Z]+)(\d{2,8})$", r"\1-\2", s)
    if not (
        re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+){1,4}", s)
        and len(s) <= 45
        and re.search(r"\d{2}", s)
    ):
        raise ValueError("Please provide one complete catalog code.")
    return s


def folder(actor):
    s = unicodedata.normalize("NFKC", actor)
    s = re.sub(r"[^\w ()·・ー-]+", "_", s).strip(" _")[:64].strip()
    if re.fullmatch(r"CON|NUL|PRN|AUX|COM\d|LPT\d", s, re.I):
        s = "_" + s
    return s or "未知演员"


def lookup(code, actor=""):
    env = child_env()
    r = subprocess.run(
        [NODE, "lookup.mjs", code],
        cwd=APP,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=45,
    )
    if r.returncode:
        raise ValueError("JavBus lookup failed or no verified detail. No submission.")
    d = json.loads(r.stdout)
    match = re.compile(
        r"(?<![A-Z0-9])" + code.replace("-", r"[-_. ]?") + r"(?![A-Z0-9])", re.I
    )
    if not match.search(d["title"]):
        raise ValueError("Catalog code mismatch.")
    actors = list(dict.fromkeys(x.strip() for x in d["actors"] if x and x.strip()))
    if actor and actor not in actors:
        raise ValueError("Actor must match a listed name.")
    dest = BASE + "/" + folder(actor or (actors[0] if actors else ""))
    items = {}
    for row in d["rows"]:
        h = row["id"].lower()
        if not re.fullmatch("[0-9a-f]{40}", h) or not match.search(row["title"]):
            continue
        if re.search(
            r"\.(exe|scr|bat|cmd|zip|rar|7z|iso|lnk|js|msi)\b", row["title"], re.I
        ):
            continue
        if not 100 * 1024**2 <= (row["numberSize"] or 0) <= 100 * 1024**3:
            continue
        items[h] = {
            "hash": h,
            "label": row["title"][:140],
            "hd": row["isHD"],
            "subtitles": row["hasSubtitle"],
            "size": row["size"],
            "date": row["shareDate"],
        }
    rows = sorted(
        items.values(), key=lambda x: (x["hd"], x["date"] or ""), reverse=True
    )
    return dict(code=code, actors=actors, directory=dest, candidates=rows)
