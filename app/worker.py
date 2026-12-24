import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import batch_m3u8 as batch
import httpx

ROOT = Path("/library")
Q = Path("/data/queue")
FF = "/usr/bin/ffmpeg"
batch.QUALITIES = tuple(reversed(batch.QUALITIES))
batch.is_placeholder = lambda name: False
PAGES = ("missav.ws", "thisav2.com", "missav.ai")


def allowed(url, hosts):
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc not in hosts or "\\" in url or len(url) > 4096:
        raise ValueError("Unsupported source")
    return url


def fetch(url, ref, proxy=None, timeout=15, retries=1):
    allowed(url, batch.HOSTS)
    try:
        with httpx.stream(
            "GET",
            url,
            headers={"Referer": ref, "User-Agent": batch.USER_AGENT},
            timeout=min(timeout, 20),
            follow_redirects=False,
        ) as r:
            if r.status_code != 200:
                return r.status_code, b""
            b = bytearray()
            for chunk in r.iter_bytes():
                b.extend(chunk)
                if len(b) > 64 * 1024 * 1024:
                    raise batch.DownloadError("Oversized response")
            return 200, bytes(b)
    except httpx.HTTPError:
        raise batch.DownloadError("CDN unavailable") from None


batch.http_get = fetch


def source(code, page=""):
    urls = (
        [allowed(page, PAGES)]
        if page
        else ["https://" + h + "/cn/" + code.lower() for h in PAGES[:2]]
    )
    errors = []
    for url in urls:
        host = urlsplit(url).hostname
        ref = "https://" + host + "/"
        try:
            r = httpx.get(
                url,
                timeout=8,
                follow_redirects=False,
                headers={"User-Agent": batch.USER_AGENT},
            )
            if r.status_code != 200:
                errors.append(host + " HTTP " + str(r.status_code))
                continue
            tag = re.search(r"<title[^>]*>([^<]+)", r.text, re.I)
            if not tag or not re.search(
                r"(?<![a-z0-9])" + code.replace("-", r"[-_ ]?") + r"(?![a-z0-9])",
                tag[1],
                re.I,
            ):
                errors.append(host + " unverified title")
                continue
            ids = set(batch.SURRIT_UUID_RE.findall(r.text))
            if not ids:
                ids = set(batch.extract_uuids(r.text))
            if len(ids) != 1:
                errors.append(host + " missing or ambiguous media ID")
                continue
            uid = ids.pop()
            if not re.fullmatch("[a-f0-9-]{36}", uid):
                continue
            for cdn in batch.HOSTS:
                base = "https://" + cdn + "/" + uid + "/"
                for part in [
                    "playlist.m3u8",
                    "1080p/video.m3u8",
                    "720p/video.m3u8",
                    "480p/video.m3u8",
                    "360p/video.m3u8",
                ]:
                    link = base + part
                    status, body = fetch(link, ref)
                    if status != 200 or not body.startswith(b"#EXTM3U"):
                        continue
                    pl = body.decode()
                    if "#EXT-X-STREAM-INF" in pl:
                        link = batch.pick_variant(pl, link)
                        if not link:
                            continue
                        pl = batch.curl_fetch(link, ref, None).decode()
                    if "#EXT-X-KEY" in pl or "#EXT-X-ENDLIST" not in pl:
                        continue
                    segs = batch.parse_m3u8(pl)
                    if not segs or len(segs) > 30000:
                        continue
                    for _, part_url in segs:
                        allowed(urljoin(link, part_url), batch.HOSTS)
                    return link, ref, pl
            errors.append(host + " no usable playlist")
        except (ValueError, httpx.HTTPError, batch.DownloadError):
            errors.append(host + " source unavailable")
    raise ValueError("; ".join(errors) or "No verified source")


def write(p, **d):
    if p.stem == "health":
        p = Q / ("pulse-" + str(int(time.time())) + ".json")
        for x in Q.glob("pulse-*.json"):
            if time.time() - x.stat().st_mtime > 180:
                x.unlink(missing_ok=True)
    else:
        p = Q / (p.stem + "-" + str(time.time_ns()) + ".json")
    temp = p.with_suffix(".new")
    temp.write_text(json.dumps(dict(d, updated=time.time())))
    temp.replace(p)


def heartbeat():
    while True:
        write(
            Q / "health.json",
            state="running",
            ffmpeg=Path(FF).is_file(),
            writable=os.access(ROOT, os.W_OK),
        )
        time.sleep(10)


def transfer(code, out, src, notify):
    link, ref, pl = src
    key = hashlib.sha256(pl.encode()).hexdigest()[:16]
    tmp = out.parent / (".hls-" + code + "-" + key)
    tmp.mkdir(exist_ok=True)
    if tmp.is_symlink() or (tmp / code).is_symlink():
        raise ValueError("Invalid staging path")
    mp = tmp / (code + ".mp4")
    if mp.is_symlink():
        raise ValueError("Invalid staging file")
    if mp.exists():
        mp.unlink()
    orig = batch.curl_fetch
    batch.curl_fetch = lambda u, r, p: pl.encode() if u == link else orig(u, r, p)
    try:
        with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink):
            ts = batch.download_video(
                code,
                link,
                ref,
                tmp,
                None,
                None,
                6,
                None,
                True,
                None,
                progress_callback=notify,
                max_rounds=2,
            )
        subprocess.run(
            [
                FF,
                "-nostdin",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                "mpegts",
                "-i",
                str(ts),
                "-c",
                "copy",
                "-f",
                "mp4",
                str(mp),
            ],
            capture_output=True,
            check=True,
            timeout=3600,
        )
    finally:
        batch.curl_fetch = orig
    r = subprocess.run(
        [
            FF,
            "-hide_banner",
            "-i",
            str(mp),
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        timeout=60,
    )
    m = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    if not m or r.returncode:
        raise ValueError("Video check failed")
    duration = sum(t for t, _ in batch.parse_m3u8(pl))
    if abs(int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) - duration) > max(
        2, duration * 0.01
    ):
        raise ValueError("Duration mismatch")
    if out.exists():
        raise ValueError("File already exists")
    mp.rename(out)
    shutil.rmtree(tmp, ignore_errors=True)


def run(p):
    j = json.loads(p.read_text(encoding="utf-8-sig"))
    code = j["code"]
    actor = j["actor"]
    if not re.fullmatch("[A-Z0-9-]{3,45}", code) or not re.fullmatch(
        r"[\w ()·・ー-]{1,64}", actor
    ):
        raise ValueError("Invalid job")
    folder = ROOT / actor
    if folder.is_symlink() or folder.resolve().parent != ROOT:
        raise ValueError("Invalid folder")
    out = folder / (code + ".mp4")

    def note(state, **kw):
        write(p.with_suffix(".json"), state=state, code=code, **kw)

    if out.exists():
        return note("exists")
    note("checking")
    src = source(code, j.get("page", ""))
    link, ref, pl = src
    parts = batch.parse_m3u8(pl)
    if len(parts) < 2 or sum(x[0] for x in parts) < 60:
        raise ValueError("Short preview rejected")
    status, data = fetch(urljoin(link, parts[0][1]), ref)
    if status != 200 or not batch.looks_like_ts(data):
        raise ValueError("First segment unavailable")
    if j["mode"] == "check":
        return note("available", segments=len(parts))
    if j["mode"] == "switch":
        note("ready")
        for _ in range(120):
            if p.with_suffix(".go").exists():
                break
            time.sleep(1)
        else:
            return note("expired")
    elif j["mode"] != "direct":
        raise ValueError("Unknown mode")
    folder.mkdir(exist_ok=True)
    note("downloading", total=len(parts))

    def notify(n, t):
        if n % 100 == 0 or n == t:
            note("downloading", done=n, total=t)

    transfer(code, out, src, notify)
    note("complete", size=out.stat().st_size)


def selftest():
    subprocess.run([FF, "-version"], stdout=subprocess.DEVNULL, check=True)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".missav-check-") as d:
        f = Path(d) / "check"
        f.write_text("ok")
        test = Path(d) / "test.mp4"
        subprocess.run(
            [
                FF,
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=320x180:rate=25",
                "-t",
                "4",
                "-g",
                "25",
                "-c:v",
                "libx264",
                "-f",
                "hls",
                "-hls_time",
                "1",
                str(Path(d) / "test.m3u8"),
            ],
            check=True,
        )
        playlist = (Path(d) / "test.m3u8").read_text()
        original = batch.http_get
        try:
            batch.http_get = lambda url, *a, **kw: (
                200,
                (Path(d) / urlsplit(url).path.split("/")[-1]).read_bytes(),
            )
            transfer(
                "test",
                test,
                ("https://surrit.com/test.m3u8", "", playlist),
                lambda n, t: None,
            )
            print("NAS write, HLS merge and decode test passed")
        except Exception as e:
            write(Q / "checkerror.json", reason=type(e).__name__)
        finally:
            batch.http_get = original
        write(Q / "selftest.json", state="passed" if test.exists() else "failed")
        if not test.is_file():
            raise RuntimeError("HLS self-test failed")


def main():
    selftest()
    threading.Thread(target=heartbeat, daemon=True).start()
    print("NAS worker ready")
    while True:
        for p in sorted(Q.glob("*.job")):
            if not re.fullmatch("[a-f0-9]{32}", p.stem):
                continue
            try:
                run(p)
            except Exception as e:
                write(p.with_suffix(".json"), state="failed", reason=type(e).__name__)
            p.unlink(missing_ok=True)
            p.with_suffix(".go").unlink(missing_ok=True)
        time.sleep(2)


if __name__ == "__main__":
    main()
