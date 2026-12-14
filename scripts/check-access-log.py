#!/usr/bin/env python3
"""Check the nginx image access log and error log.

stdout: the JSON line keeps a truncated client IP. The error log is stderr
at crit, so an unreadable file does not show up there.

syslog: a UDP listener on the host must receive the access line and an error
line. 127.0.0.1 inside the container is not that listener, so the container
uses host.docker.internal (the playground image check). The website image
check fails when the listener gets no datagram. Neither line may show up on
stdout or stderr.
"""

import json
import socket
import subprocess
import sys
import threading
import time

FULL_IP = "203.0.113.77"
MASKED_IP = "203.0.113.0"
QUERY_SECRET = "SECRET"
REFERER = "https://example.com/return?session=REFQUERY"
FORBIDDEN = (FULL_IP, QUERY_SECRET, REFERER, "REFQUERY")

ERROR_FILE = "shellui-unreadable.html"
ERROR_QUERY = "ERRTOKEN"
ERROR_REFERER = "https://example.com/errpage?session=ERRREF"
ERROR_MARKERS = (ERROR_FILE, ERROR_QUERY, "ERRREF", "Permission denied")
# The access line records the path, so the file name is allowed on stdout.
# The query, the Referer, and the error text are not.
ERROR_LEAKS = (ERROR_QUERY, "ERRREF", "Permission denied")

SYSLOG_CONTAINER = "shellui-ai-syslog"


def run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True)


def usage() -> None:
    raise SystemExit(
        "usage: check-access-log.py stdout BASE_URL CONTAINER\n"
        "       check-access-log.py syslog IMAGE"
    )


def wait_for_health(base: str) -> None:
    url = base.rstrip("/") + "/health"
    for _ in range(30):
        result = run(["curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}", url])
        if result.returncode == 0 and result.stdout.strip() == "200":
            return
        time.sleep(1)
    raise SystemExit(f"{url} did not return 200")


def probe(base: str) -> None:
    url = base.rstrip("/") + "/?token=" + QUERY_SECRET
    result = run(
        [
            "curl",
            "-sS",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            "-H",
            f"X-Forwarded-For: {FULL_IP}",
            "-H",
            f"Referer: {REFERER}",
            "-A",
            "shellui-access-log-check",
            url,
        ]
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "probe curl failed")
    code = result.stdout.strip()
    if code not in {"200", "404"}:
        raise SystemExit(f"probe returned {code}")


def request_unreadable(base: str) -> str:
    url = base.rstrip("/") + f"/{ERROR_FILE}?token={ERROR_QUERY}"
    result = run(
        [
            "curl",
            "-sS",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            "-H",
            f"X-Forwarded-For: {FULL_IP}",
            "-H",
            f"Referer: {ERROR_REFERER}",
            "-A",
            "shellui-access-log-check",
            url,
        ]
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "unreadable-file curl failed")
    return result.stdout.strip()


def make_unreadable(container: str) -> None:
    script = (
        f"printf x > /usr/share/nginx/html/{ERROR_FILE}"
        f" && chmod 000 /usr/share/nginx/html/{ERROR_FILE}"
    )
    result = run(["docker", "exec", "-u", "0", container, "sh", "-c", script])
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "could not create unreadable file")


def logs(container: str) -> tuple[str, str]:
    result = run(["docker", "logs", container])
    return result.stdout, result.stderr


def contains(text: str, label: str, needles: tuple[str, ...], problems: list[str]) -> None:
    for needle in needles:
        if needle in text:
            problems.append(f"{label} contains {needle}")


def access_log_lines(config: str) -> list[str]:
    found: list[str] = []
    for line in config.splitlines():
        stripped = line.strip()
        if stripped.startswith("access_log"):
            found.append(stripped)
    return found


def error_log_lines(config: str) -> list[str]:
    found: list[str] = []
    for line in config.splitlines():
        stripped = line.strip()
        if stripped.startswith("error_log"):
            found.append(stripped)
    return found


def read_container_file(container: str, path: str) -> str:
    result = run(["docker", "exec", container, "cat", path])
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or f"could not read {path}")
    return result.stdout


def check_effective_config(
    container: str,
    mode: str,
    problems: list[str],
    syslog_address: str = "",
) -> None:
    parts = [
        read_container_file(container, "/etc/nginx/nginx.conf"),
        read_container_file(container, "/etc/nginx/conf.d/default.conf"),
        read_container_file(container, "/tmp/shellui-access-log.conf"),
        read_container_file(container, "/tmp/shellui-error-log.conf"),
    ]
    text = "\n".join(parts)
    if "/var/log/nginx/access.log" in text or "/dev/stdout" in parts[0]:
        problems.append("image default access log is still configured")
    if "/var/log/nginx/error.log" in text:
        problems.append("image default error log is still configured")
    if "include /tmp/shellui-error-log.conf;" not in parts[0]:
        problems.append("main nginx.conf does not include the error log snippet")

    sinks = [line for line in access_log_lines(text) if line != "access_log off;"]
    errors = error_log_lines(text)
    if mode == "stdout":
        expected = "access_log /dev/stdout shellui_access;"
        if sinks != [expected]:
            problems.append(f"expected one stdout access log, found {sinks!r}")
        if errors != ["error_log stderr crit;"]:
            problems.append(f"expected stderr crit error log, found {errors!r}")
        return

    expected_access = f"access_log syslog:server={syslog_address},tag=ai_site shellui_access;"
    expected_errors = [
        f"error_log syslog:server={syslog_address},tag=ai_site warn;",
        "error_log /dev/null emerg;",
    ]
    if sinks != [expected_access]:
        problems.append(f"expected one syslog access log, found {sinks!r}")
    if errors != expected_errors:
        problems.append(f"expected syslog warn plus /dev/null emerg, found {errors!r}")
    for line in (*sinks, *errors):
        if "stderr" in line or "/dev/stdout" in line or "access.log" in line or "error.log" in line:
            problems.append(f"syslog sink also names another log: {line!r}")


def access_records(payload: str) -> list[dict]:
    records: list[dict] = []
    for line in payload.splitlines():
        start = line.find("{")
        end = line.rfind("}")
        if start < 0 or end <= start:
            continue
        try:
            record = json.loads(line[start : end + 1])
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and "client_ip" in record:
            records.append(record)
    return records


def access_record_problems(records: list[dict]) -> list[str]:
    problems: list[str] = []
    home = [record for record in records if record.get("path") == "/"]
    if not home:
        problems.append("syslog access line has no path /")
    for record in records:
        path = str(record.get("path", ""))
        if "?" in path or QUERY_SECRET in path:
            problems.append(f"syslog access path keeps a query: {path!r}")
        if record.get("client_ip") == FULL_IP:
            problems.append("syslog access line keeps the full client IP")
        if "referer" in record or "http_referer" in record:
            problems.append("syslog access line records Referer")
    if home and home[0].get("client_ip") != MASKED_IP:
        problems.append(f"syslog client_ip is {home[0].get('client_ip')!r}")
    return problems


class UdpCapture:
    """Host UDP socket. Bind all interfaces so host-gateway can deliver."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", 0))
        self.port = self.sock.getsockname()[1]
        self._chunks: list[bytes] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        self.sock.settimeout(0.5)
        while not self._stop.is_set():
            try:
                data, _addr = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            with self._lock:
                self._chunks.append(data)

    def text(self) -> str:
        with self._lock:
            data = b"\n".join(self._chunks)
        return data.decode("utf-8", errors="replace")

    def close(self) -> None:
        self._stop.set()
        self.sock.close()
        self._thread.join(timeout=2)


def check_stdout(base: str, container: str) -> int:
    wait_for_health(base)
    probe(base)
    problems: list[str] = []
    stdout = ""
    stderr = ""
    for _ in range(20):
        stdout, stderr = logs(container)
        if f'"client_ip":"{MASKED_IP}"' in stdout:
            break
        time.sleep(0.25)
    else:
        problems.append(f"stdout log missing client_ip {MASKED_IP}")

    make_unreadable(container)
    code = request_unreadable(base)
    if code != "403":
        problems.append(f"unreadable file returned {code}, expected 403")
    # Give a late error line time to reach stderr if the level is too low.
    time.sleep(1)
    stdout, stderr = logs(container)
    if f'"client_ip":"{MASKED_IP}"' not in stdout:
        problems.append(f"stdout log missing client_ip {MASKED_IP}")
    contains(stdout, "stdout", (*FORBIDDEN, *ERROR_LEAKS), problems)
    contains(stderr, "stderr", (*FORBIDDEN, *ERROR_LEAKS, ERROR_FILE), problems)
    check_effective_config(container, "stdout", problems)

    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print("stdout access log ok")
    return 0


def published_port(container: str) -> str:
    result = run(["docker", "port", container, "8080"])
    if result.returncode != 0 or not result.stdout.strip():
        raise SystemExit(result.stderr.strip() or "docker port returned no mapping")
    return result.stdout.strip().splitlines()[0].rsplit(":", 1)[-1]


def check_syslog(image: str) -> int:
    run(["docker", "rm", "-f", SYSLOG_CONTAINER])
    capture = UdpCapture()
    address = f"host.docker.internal:{capture.port}"
    problems: list[str] = []
    payload = ""
    stdout = ""
    stderr = ""
    stdio_needles = (*FORBIDDEN, *ERROR_LEAKS, ERROR_FILE)
    try:
        started = run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                SYSLOG_CONTAINER,
                "--add-host",
                "host.docker.internal:host-gateway",
                "-p",
                "127.0.0.1::8080",
                "-e",
                f"SHELLUI_ACCESS_LOG_SYSLOG_ADDRESS={address}",
                image,
            ]
        )
        if started.returncode != 0:
            raise SystemExit(started.stderr.strip() or "could not start syslog container")

        base = f"http://127.0.0.1:{published_port(SYSLOG_CONTAINER)}"
        wait_for_health(base)
        probe(base)

        payload = ""
        for _ in range(40):
            payload = capture.text()
            if f'"client_ip":"{MASKED_IP}"' in payload:
                break
            time.sleep(0.25)
        else:
            problems.append("syslog listener received no access line")

        time.sleep(1)
        payload = capture.text()
        if "ai_site:" not in payload:
            problems.append("syslog datagram is missing tag ai_site")
        for needle in FORBIDDEN:
            if needle in payload:
                problems.append(f"syslog access payload contains {needle}")
        problems.extend(access_record_problems(access_records(payload)))

        stdout, stderr = logs(SYSLOG_CONTAINER)
        if '"client_ip"' in stdout or '"client_ip"' in stderr:
            problems.append("access log line was written outside syslog")
        contains(stdout, "stdout", stdio_needles, problems)
        contains(stderr, "stderr", stdio_needles, problems)

        make_unreadable(SYSLOG_CONTAINER)
        code = request_unreadable(base)
        if code != "403":
            problems.append(f"unreadable file returned {code}, expected 403")

        for _ in range(40):
            payload = capture.text()
            if all(marker in payload for marker in ERROR_MARKERS):
                break
            time.sleep(0.25)
        else:
            missing = [marker for marker in ERROR_MARKERS if marker not in payload]
            problems.append(f"syslog listener missing error line markers {missing!r}")

        time.sleep(1)
        payload = capture.text()
        for needle in FORBIDDEN:
            if needle in payload:
                problems.append(f"syslog payload contains {needle}")
        stdout, stderr = logs(SYSLOG_CONTAINER)
        if '"client_ip"' in stdout or '"client_ip"' in stderr:
            problems.append("access log line was written outside syslog")
        contains(stdout, "stdout", stdio_needles, problems)
        contains(stderr, "stderr", stdio_needles, problems)
        check_effective_config(SYSLOG_CONTAINER, "syslog", problems, address)
    finally:
        payload = capture.text() or payload
        capture.close()

    if problems:
        print("\n".join(problems), file=sys.stderr)
        print("--- syslog ---", file=sys.stderr)
        print(payload, file=sys.stderr)
        print("--- stdout ---", file=sys.stderr)
        print(stdout, file=sys.stderr)
        print("--- stderr ---", file=sys.stderr)
        print(stderr, file=sys.stderr)
        return 1
    print(f"syslog access and error lines ok at {address}")
    return 0


def main() -> int:
    if len(sys.argv) < 2:
        usage()
    mode = sys.argv[1]
    if mode == "stdout" and len(sys.argv) == 4:
        return check_stdout(sys.argv[2], sys.argv[3])
    if mode == "syslog" and len(sys.argv) == 3:
        return check_syslog(sys.argv[2])
    usage()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
