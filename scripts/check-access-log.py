#!/usr/bin/env python3
"""Check the nginx image access log omits secrets and honors the syslog switch."""

import subprocess
import sys
import time

FULL_IP = "203.0.113.77"
MASKED_IP = "203.0.113.0"
QUERY_SECRET = "SECRET"
REFERER = "https://example.com/return?session=REFQUERY"
FORBIDDEN = (FULL_IP, QUERY_SECRET, REFERER, "REFQUERY")


def run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True)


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


def logs(container: str) -> tuple[str, str]:
    result = run(["docker", "logs", container])
    return result.stdout, result.stderr


def forbidden_in(text: str, label: str, problems: list[str]) -> None:
    for needle in FORBIDDEN:
        if needle in text:
            problems.append(f"{label} contains {needle}")


def access_log_lines(config: str) -> list[str]:
    found: list[str] = []
    for line in config.splitlines():
        stripped = line.strip()
        if stripped.startswith("access_log"):
            found.append(stripped)
    return found


def read_container_file(container: str, path: str) -> str:
    result = run(["docker", "exec", container, "cat", path])
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or f"could not read {path}")
    return result.stdout


def check_effective_config(container: str, mode: str, problems: list[str]) -> None:
    parts = [
        read_container_file(container, "/etc/nginx/nginx.conf"),
        read_container_file(container, "/etc/nginx/conf.d/default.conf"),
        read_container_file(container, "/tmp/shellui-access-log.conf"),
    ]
    text = "\n".join(parts)
    if "/var/log/nginx/access.log" in text or "/dev/stdout" in parts[0]:
        problems.append("image default access log is still configured")
    sinks = [line for line in access_log_lines(text) if line != "access_log off;"]
    if mode == "stdout":
        expected = "access_log /dev/stdout shellui_access;"
    else:
        expected_prefix = "access_log syslog:server="
        if len(sinks) != 1 or not sinks[0].startswith(expected_prefix):
            problems.append(f"expected one syslog access log, found {sinks!r}")
            return
        if "/dev/stdout" in sinks[0] or "access.log" in sinks[0]:
            problems.append(f"syslog sink also names another log: {sinks[0]!r}")
        return
    if sinks != [expected]:
        problems.append(f"expected one stdout access log, found {sinks!r}")


def main() -> int:
    if len(sys.argv) != 4:
        raise SystemExit("usage: check-access-log.py stdout|syslog BASE_URL CONTAINER")
    mode, base, container = sys.argv[1:]
    if mode not in {"stdout", "syslog"}:
        raise SystemExit("mode must be stdout or syslog")

    wait_for_health(base)
    probe(base)
    problems: list[str] = []

    if mode == "stdout":
        stdout = ""
        stderr = ""
        for _ in range(20):
            stdout, stderr = logs(container)
            if f'"client_ip":"{MASKED_IP}"' in stdout:
                break
            time.sleep(0.25)
        else:
            problems.append(f"stdout log missing client_ip {MASKED_IP}")
        forbidden_in(stdout, "stdout", problems)
        forbidden_in(stderr, "stderr", problems)
    else:
        conf = run(["docker", "exec", container, "cat", "/tmp/shellui-access-log.conf"])
        if conf.returncode != 0:
            problems.append(conf.stderr.strip() or "could not read access log conf")
        else:
            text = conf.stdout
            if text.count("access_log") != 1 or "stdout" in text or "access.log" in text:
                problems.append(f"syslog conf is not syslog-only: {text!r}")
            elif not text.startswith("access_log syslog:server=") or ",tag=ai_site " not in text:
                problems.append(f"syslog conf is {text!r}")
        stdout = ""
        stderr = ""
        for _ in range(8):
            time.sleep(0.25)
            stdout, stderr = logs(container)
            if any(needle in stdout for needle in (*FORBIDDEN, '"client_ip"')):
                break
        if '"client_ip"' in stdout or '"client_ip"' in stderr:
            problems.append("access log line was written outside syslog")
        forbidden_in(stdout, "stdout", problems)
        forbidden_in(stderr, "stderr", problems)

    check_effective_config(container, mode, problems)

    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
