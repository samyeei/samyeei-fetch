"""Bounded failover for zlib v0.0.19. Never persist credentials or mirror choices."""
import json
import os
import subprocess
import time

from core import child_env

# Only public HTTPS origins shipped with the pinned client, also checked by doctor.
ORIGINS = ("https://z-lib.by", "https://z-library.ec", "https://z-library.website", "https://z-lib.gd")
_cached = None
_until = 0


class BookError(RuntimeError):
    pass


class Offline(BookError):
    def __init__(self):
        super().__init__("电子书服务连接失败，请稍后重试或检查 Zlib 网络设置。")


def run(args, domain, timeout):
    env = child_env()
    if domain:
        env["ZLIB_DOMAIN"] = domain
    try:
        p = subprocess.run(["zlib", *args, "--json"], env=env, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Offline() from None
    if p.returncode == 4:
        raise Offline()
    if p.returncode:
        raise BookError("Zlib 请求失败，请检查登录状态、下载额度或所选版本。")
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise BookError("Zlib 返回格式异常，请稍后重试。") from None


def candidates():
    try:
        rows = run(["doctor"], None, 15)
    except BookError:
        raise Offline() from None
    if not isinstance(rows, list):
        raise Offline()
    healthy = {
        row.get("domain") for row in rows
        if isinstance(row, dict) and isinstance(row.get("domain"), str)
        and row.get("status") == "healthy" and row.get("http_status") == 200
        and row.get("final_url") == row["domain"] + "/eapi/info/domains"
    }
    return [url for url in ORIGINS if url in healthy]


def execute(*args, log):
    global _cached, _until
    # Probe before downloads. Never replay a transfer that may have consumed quota.
    download = args[0] == "download"
    probe = ("profile",) if download else args
    primary = child_env().get("ZLIB_DOMAIN", "").strip().rstrip("/") or None
    enabled = os.getenv("ZLIB_AUTO_FAILOVER", "true").lower() == "true" and (
        primary is None or primary in ORIGINS
    )
    current = _cached if enabled and time.monotonic() < _until else None
    domain = current or primary
    try:
        result = run(probe, domain, 20)
    except Offline:
        if not enabled:
            raise
        _cached = None
        log(stage="zlib-network-error")
        choices = [url for url in candidates() if url != domain]
        for url in choices[:2]:
            try:
                result = run(probe, url, 20)
            except Offline:
                continue
            domain = _cached = url
            _until = time.monotonic() + 1800
            log(stage="zlib-failover-ok")
            break
        else:
            raise Offline()
    if not download:
        return result
    try:
        return run(args, domain, 180)
    except Offline:
        _cached = None
        raise BookError("电子书传输中断，未重复提交。请检查下载额度后重试。") from None
