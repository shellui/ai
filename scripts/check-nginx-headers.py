#!/usr/bin/env python3
"""Check a running shellui.ai nginx image with curl."""

import base64
import hashlib
import re
import subprocess
import sys
import time
from pathlib import Path

HEADER_FILE = Path("/tmp/shellui-ai-headers")
BODY_FILE = Path("/tmp/shellui-ai-body")
SCRIPT_RE = re.compile(rb"<script\b([^>]*)>(.*?)</script>", re.I | re.S)
STYLE_RE = re.compile(rb"<style\b([^>]*)>(.*?)</style>", re.I | re.S)
SRC_RE = re.compile(rb"""<script\b[^>]*\ssrc=["']([^"']+)["']""", re.I)


def fetch(url: str, curl_args: list[str] | None = None) -> tuple[str, str, bytes]:
    command = ["curl", "-sS", "-D", str(HEADER_FILE), "-o", str(BODY_FILE), "-w", "%{http_code}"]
    if curl_args:
        command.extend(curl_args)
    command.append(url)
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or f"curl failed for {url}")
    return result.stdout.strip(), HEADER_FILE.read_text(), BODY_FILE.read_bytes()


def header_map(text: str) -> dict[str, str]:
    found: dict[str, list[str]] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        found.setdefault(name.lower().strip(), []).append(value.strip())
    return {name: ", ".join(values) for name, values in found.items()}


def directives(policy: str) -> dict[str, list[str]]:
    parsed: dict[str, list[str]] = {}
    for part in policy.split(";"):
        bits = part.strip().split()
        if bits:
            parsed[bits[0]] = bits[1:]
    return parsed


def source_hash(content: bytes) -> str:
    return base64.b64encode(hashlib.sha256(content).digest()).decode()


def wait_for_health(base: str) -> None:
    url = base.rstrip("/") + "/health"
    for _ in range(30):
        try:
            code, _headers, body = fetch(url)
        except SystemExit:
            time.sleep(1)
            continue
        if code == "200" and body.strip() == b"ok":
            return
        time.sleep(1)
    raise SystemExit("/health did not return 200 ok")


def check_headers(path: str, headers: dict[str, str], parsed: dict[str, list[str]], body: bytes, problems: list[str]) -> None:
    required = {
        "x-content-type-options": "nosniff",
        "referrer-policy": "strict-origin-when-cross-origin",
        "x-frame-options": "DENY",
        "permissions-policy": "camera=(), microphone=(), geolocation=()",
    }
    for name, value in required.items():
        if headers.get(name, "").lower() != value.lower():
            problems.append(f"{path} {name} is {headers.get(name, 'missing')!r}")
    hsts = headers.get("strict-transport-security", "")
    if "max-age=31536000" not in hsts or "includesubdomains" not in hsts.lower():
        problems.append(f"{path} HSTS is {hsts!r}")
    if "preload" in hsts.lower():
        problems.append(f"{path} HSTS includes preload")
    expected = {
        "default-src": ["'self'"],
        "base-uri": ["'self'"],
        "object-src": ["'none'"],
        "frame-ancestors": ["'none'"],
        "form-action": ["'none'"],
    }
    for name, value in expected.items():
        if parsed.get(name) != value:
            problems.append(f"{path} {name} is {parsed.get(name)}")
    script_src = parsed.get("script-src", [])
    style_src = parsed.get("style-src", [])
    if "'self'" not in script_src or "'unsafe-inline'" in script_src:
        problems.append(f"{path} script-src is {script_src}")
    if "'self'" not in style_src or "'unsafe-inline'" in style_src:
        problems.append(f"{path} style-src is {style_src}")
    if b"data:image" in body and "data:" not in parsed.get("img-src", []):
        problems.append(f"{path} img-src does not allow the data image in CSS")


def check_document(base: str, path: str, problems: list[str]) -> None:
    code, header_text, body = fetch(base.rstrip("/") + path)
    if code != "200":
        problems.append(f"{path} returned {code}")
        return
    headers = header_map(header_text)
    parsed = directives(headers.get("content-security-policy", ""))
    check_headers(path, headers, parsed, body, problems)
    script_src = parsed.get("script-src", [])
    style_src = parsed.get("style-src", [])
    saw_theme = False
    for attrs, content in SCRIPT_RE.findall(body):
        if re.search(br"(?:^|\s)src\s*=", attrs, re.I):
            continue
        token = f"'sha256-{source_hash(content)}'"
        if token not in script_src:
            problems.append(f"{path} inline script is not allowed by script-src")
        if b'localStorage.getItem("theme")' in content:
            saw_theme = True
    for _attrs, content in STYLE_RE.findall(body):
        token = f"'sha256-{source_hash(content)}'"
        if token not in style_src:
            problems.append(f"{path} inline style is not allowed by style-src")
    if path != "/":
        return
    if not saw_theme:
        problems.append("homepage is missing the theme boot script")
    if re.search(br"(?:^|\s)style\s*=", body, re.I):
        problems.append("homepage still has a style attribute")
    srcs = SRC_RE.findall(body)
    if not srcs:
        problems.append("homepage has no external script")
    saw_handlers = False
    for src in srcs:
        if not src.startswith(b"/") or src.startswith(b"//"):
            problems.append(f"script src is not same-origin: {src.decode()}")
            continue
        script_code, _headers, script = fetch(base.rstrip("/") + src.decode())
        if script_code != "200":
            problems.append(f"{src.decode()} returned {script_code}")
            continue
        if b".theme-toggle" in script and b"[data-copy]" in script:
            saw_handlers = True
    if not saw_handlers:
        problems.append("theme toggle and copy button script is not served from this origin")


def check_status(
    base: str,
    path: str,
    expected: str,
    problems: list[str],
    absent: bytes | None = None,
    present: bytes | None = None,
    curl_args: list[str] | None = None,
) -> None:
    code, header_text, body = fetch(base.rstrip("/") + path, curl_args)
    if code != expected:
        problems.append(f"{path} returned {code}")
    if absent is not None and absent in body:
        problems.append(f"{path} returned planted content")
    if present is not None and present not in body:
        problems.append(f"{path} did not return the expected body")
    headers = header_map(header_text)
    parsed = directives(headers.get("content-security-policy", ""))
    check_headers(path, headers, parsed, body, problems)



def check_cache(path: str, headers: dict[str, str], expected: str, problems: list[str]) -> None:
    value = headers.get("cache-control", "")
    if value.lower() != expected.lower():
        problems.append(f"{path} Cache-Control is {value!r}, expected {expected!r}")
    if "etag" not in headers:
        problems.append(f"{path} missing ETag")


def check_caching(base: str, problems: list[str]) -> None:
    code, header_text, body = fetch(base.rstrip("/") + "/")
    if code != "200":
        problems.append(f"/ returned {code} while checking cache headers")
        return
    check_cache("/", header_map(header_text), "no-cache", problems)

    raw_code, raw_headers, _ = fetch(base.rstrip("/") + "/", ["-H", "Accept-Encoding: gzip"])
    if raw_code != "200" or "gzip" not in header_map(raw_headers).get("content-encoding", "").lower():
        problems.append(
            f"/ Content-Encoding is {header_map(raw_headers).get('content-encoding', 'missing')!r}"
        )

    for path in ("/robots.txt", "/llms.txt", "/sitemap.xml"):
        code, header_text, _ = fetch(base.rstrip("/") + path)
        if code != "200":
            problems.append(f"{path} returned {code}")
            continue
        check_cache(path, header_map(header_text), "no-cache", problems)

    for path in ("/favicon.ico", "/apple-touch-icon.png"):
        code, header_text, _ = fetch(base.rstrip("/") + path)
        if code != "200":
            problems.append(f"{path} returned {code}")
            continue
        check_cache(
            path,
            header_map(header_text),
            "public, max-age=86400, stale-while-revalidate=604800",
            problems,
        )

    script = re.search(rb"src=[\"'](/assets/[^\"']+)[\"']", body)
    if not script:
        problems.append("homepage has no /assets/ script to check cache headers")
    else:
        path = script.group(1).decode()
        code, header_text, _ = fetch(base.rstrip("/") + path)
        if code != "200":
            problems.append(f"{path} returned {code}")
        else:
            check_cache(
                path,
                header_map(header_text),
                "public, max-age=31536000, immutable",
                problems,
            )

    image = re.search(rb"(?:href|src)=[\"'](/img/[^\"']+)[\"']", body)
    if not image:
        problems.append("homepage has no /img/ file to check cache headers")
    else:
        path = image.group(1).decode()
        code, header_text, _ = fetch(base.rstrip("/") + path)
        if code != "200":
            problems.append(f"{path} returned {code}")
        else:
            check_cache(
                path,
                header_map(header_text),
                "public, max-age=31536000, immutable",
                problems,
            )

    code, header_text, _ = fetch(base.rstrip("/") + "/no-such-shellui-path")
    if code != "404":
        problems.append(f"/no-such-shellui-path returned {code} while checking cache headers")
    else:
        check_cache("/no-such-shellui-path", header_map(header_text), "no-cache", problems)


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: check-nginx-headers.py http://127.0.0.1:8080")
    base = sys.argv[1]
    wait_for_health(base)
    problems: list[str] = []
    check_status(base, "/health", "200", problems, present=b"ok")
    check_document(base, "/", problems)
    check_document(base, "/404.html", problems)
    check_caching(base, problems)
    check_status(base, "/no-such-shellui-path", "404", problems)
    check_status(base, "/.secret-file", "404", problems, absent=b"dotfile-secret")
    check_status(base, "/listing-test/.hidden", "404", problems, absent=b"dotfile-hidden")
    check_status(base, "/.well-known/acme-test", "200", problems, present=b"well-known-ok")
    code, header_text, _ = fetch(base.rstrip("/") + "/listing-test")
    location = header_map(header_text).get("location")
    if code != "301" or location != "/listing-test/":
        problems.append(f"/listing-test redirect is {code} {location}")
    check_status(base, "/", "400", problems, curl_args=["-H", "Content-Length: nope"])
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
