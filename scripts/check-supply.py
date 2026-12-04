#!/usr/bin/env python3
"""CI checks for pinned Actions, the skills install ref, and unattended flags."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
YES_FILES = [
    "src/_includes/agent-instructions.txt",
    "src/index.njk",
    "src/llms.txt.njk",
    "_site/index.html",
]
INSTALL_RE = re.compile(
    r"npx skills(?:@(?P<installer>\S+))? add (?P<spec>\S+) --skill shellui(?P<global> -g(?![A-Za-z]))?"
)
INSTALLER_RE = re.compile(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.]+)?$")
PIN_RE = re.compile(r"(?:[0-9a-f]{40}|v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.]+)?)$")
USES_RE = re.compile(r"^\s*(?:-\s*)?uses:\s*(\S+)")
SHA_REF_RE = re.compile(r"^.+@[0-9a-f]{40}$")
DATA_COPY_RE = re.compile(
    r'(data-copy="npx skills@\d+\.\d+\.\d+ add shellui/skills[^"]*)(")'
)
# Edges are whitespace, start or end, quotes, HTML delimiters, a semicolon,
# or a quote or bracket entity. A short cluster containing y is the yes flag.
ENTITY_RE = r"&(?:quot|apos|lt|gt|#0*34|#0*39|#0*60|#0*62|#x0*22|#x0*27|#x0*3c|#x0*3e);"
FLAG_RE = re.compile(
    r"(?:^|(?<=[\s\"'`<>;]))(?:--all|-[A-Za-z]*y[A-Za-z]*)(?=$|[\s\"'`<>;]|" + ENTITY_RE + r")",
    re.IGNORECASE,
)
CODE_RE = re.compile(r"(<code[^>]*>npx skills@[^<]*--skill shellui)(</code>)")


def strip_inline_comment(line: str) -> str:
    return re.sub(r"\s+#.*$", "", line)


def uses_problems(text: str) -> list[str]:
    problems = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = USES_RE.match(strip_inline_comment(line))
        if not match:
            continue
        value = match.group(1).strip("'\"")
        if not SHA_REF_RE.fullmatch(value):
            problems.append(f"line {number}: uses {value} is not a 40-character commit SHA")
    return problems


def has_contents_read(text: str) -> bool:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        stripped = strip_inline_comment(line).strip()
        if stripped == "permissions: contents: read":
            return True
        if stripped != "permissions:":
            continue
        indent = len(line) - len(line.lstrip())
        for child in lines[index + 1 :]:
            if not child.strip() or child.lstrip().startswith("#"):
                continue
            child_indent = len(child) - len(child.lstrip())
            if child_indent <= indent:
                break
            if re.match(r"contents:\s*read\s*$", strip_inline_comment(child).strip()):
                return True
    return False


def write_outside_deploy(text: str) -> list[str]:
    problems = []
    in_jobs = False
    current_job = None
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        code = strip_inline_comment(line)
        indent = len(code) - len(code.lstrip())
        key = code.strip()
        if indent == 0:
            in_jobs = key == "jobs:"
            current_job = None
            continue
        if in_jobs and indent == 2 and key.endswith(":") and not key.startswith("-"):
            current_job = key[:-1].strip()
        match = re.match(r"^(pages|id-token|attestations):\s*write\s*(#.*)?$", key)
        allowed = {"deploy": {"pages", "id-token"}, "publish": {"id-token", "attestations"}}
        if match and match.group(1) not in allowed.get(current_job or "", set()):
            problems.append(f"line {number}: {match.group(1)}: write is outside its job")
    return problems


def installs(text: str) -> list[dict]:
    found = []
    for match in INSTALL_RE.finditer(text):
        spec = match.group("spec")
        pin = spec.split("@", 1)[1] if spec.startswith("shellui/skills@") else None
        found.append(
            {
                "command": match.group(0),
                "installer": match.group("installer"),
                "spec": spec,
                "pin": pin,
                "global": bool(match.group("global")),
            }
        )
    return found


def pin_problems(command: dict) -> list[str]:
    problems = []
    installer = command["installer"] or ""
    if not INSTALLER_RE.fullmatch(installer):
        problems.append(f"skills installer is not a version: {command['command']}")
    if command["spec"] == "shellui/skills" or not PIN_RE.fullmatch(command["pin"] or ""):
        problems.append(f"skills repo is not pinned to a tag or commit: {command['command']}")
    return problems


def skill_problems(hidden: str, page: str, html: str) -> list[str]:
    grouped = {
        "hidden instructions": installs(hidden),
        "page": installs(page),
        "built HTML": installs(html),
    }
    problems = []
    projects = []
    globals_ = []
    for label, commands in grouped.items():
        local = [item for item in commands if not item["global"]]
        if not local:
            problems.append(f"missing skills install command in {label}")
        projects.extend(local)
        globals_.extend(item for item in commands if item["global"])
    if not projects:
        return problems
    expected = projects[0]["command"]
    if any(item["command"] != expected for item in projects):
        problems.append("visible and hidden skills commands differ")
    for label in ("hidden instructions", "built HTML"):
        if not any(item["global"] for item in grouped[label]):
            problems.append(f"missing global skills command in {label}")
    global_expected = expected + " -g"
    if any(item["command"] != global_expected for item in globals_):
        problems.append("global skills command does not match the project command")
    seen = set()
    for item in projects + globals_:
        for problem in pin_problems(item):
            if problem not in seen:
                seen.add(problem)
                problems.append(problem)
    return problems


def yes_hits(files: dict[str, str]) -> list[str]:
    hits = []
    for path in YES_FILES:
        text = files.get(path)
        if text is None:
            continue
        if "--yes" in text or FLAG_RE.search(text):
            hits.append(path)
    return hits


def with_flag_on_data_copy(text: str, flag: str) -> str:
    updated, count = DATA_COPY_RE.subn(rf"\1 {flag}\2", text, count=1)
    if count != 1:
        raise RuntimeError("skills data-copy fixture did not match")
    return updated


def with_flag_in_code(text: str, flag: str) -> str:
    updated, count = CODE_RE.subn(rf"\1 {flag}\2", text, count=1)
    if count != 1:
        raise RuntimeError("skills code fixture did not match")
    return updated


def self_test() -> list[str]:
    problems = []

    def check(ok: bool, message: str) -> None:
        if not ok:
            problems.append(f"self-test: {message}")

    sha = "11d5960a326750d5838078e36cf38b85af677262"
    check(uses_problems(f"uses: actions/checkout@{sha} # v4") == [], "pinned action should pass")
    check(uses_problems("uses: actions/checkout@v4") != [], "floating action tag should fail")
    check(has_contents_read("permissions:\n  contents: read\n"), "contents: read should pass")
    check(not has_contents_read("permissions:\n  contents: write\n"), "contents: write should fail")
    outside = "permissions:\n  pages: write\n  id-token: write\njobs:\n  deploy:\n    runs-on: ubuntu-latest\n"
    inside = (
        "permissions:\n  contents: read\n"
        "jobs:\n  build:\n    permissions:\n      contents: read\n"
        "  deploy:\n    permissions:\n      pages: write\n      id-token: write\n"
        "  indexnow:\n    permissions:\n      contents: read\n"
    )
    check(write_outside_deploy(outside) != [], "pages: write outside deploy should fail")
    check(write_outside_deploy(inside) == [], "pages: write on deploy should pass")
    publish_ok = (
        "jobs:\n  publish:\n    permissions:\n      contents: read\n"
        "      id-token: write\n      attestations: write\n"
    )
    check(write_outside_deploy(publish_ok) == [], "publish provenance permissions should pass")
    check(
        write_outside_deploy("jobs:\n  publish:\n    permissions:\n      pages: write\n") != [],
        "pages: write on publish should fail",
    )

    skills_sha = "5e3612ac292080c8ed5449f770c0b30eb46db9bb"
    project = f"npx skills@1.9.0 add shellui/skills@{skills_sha} --skill shellui"
    hidden = project + "\n" + project + " -g\n"
    page = f"<code>{project}</code>\n<button data-copy=\"{project}\"></button>"
    check(skill_problems(hidden, page, hidden + page) == [], "matching skills commands should pass")
    drifted = page.replace(skills_sha, "a" * 40)
    check(skill_problems(hidden, drifted, hidden + page) != [], "different skills commands should fail")
    unpinned = "npx skills@1.9.0 add shellui/skills --skill shellui"
    check(skill_problems(unpinned, unpinned, unpinned + " -g\n") != [], "unpinned skills repo should fail")
    branch = project.replace(skills_sha, "main")
    check(skill_problems(branch, branch, branch + " -g") != [], "branch skills ref should fail")

    index = (ROOT / "src/index.njk").read_text()
    hidden_text = (ROOT / "src/_includes/agent-instructions.txt").read_text()
    llms = (ROOT / "src/llms.txt.njk").read_text()
    try:
        mutated = with_flag_on_data_copy(index, "--yes")
    except RuntimeError as exc:
        check(False, str(exc))
        return problems
    code = re.search(r"<code[^>]*>npx skills@[^<]*</code>", mutated)
    check(code is not None and "--yes" not in code.group(0), "fixture should leave the visible code clean")
    check("--yes" not in hidden_text, "fixture should leave hidden instructions clean")
    hits = yes_hits(
        {
            "src/_includes/agent-instructions.txt": hidden_text,
            "src/index.njk": mutated,
            "src/llms.txt.njk": llms,
            "_site/index.html": "<html></html>",
        }
    )
    check(hits == ["src/index.njk"], "a --yes only on data-copy should fail")
    check(
        yes_hits(
            {
                "src/_includes/agent-instructions.txt": hidden_text,
                "src/index.njk": index,
                "src/llms.txt.njk": llms,
                "_site/index.html": "<html></html>",
            }
        )
        == [],
        "current page sources should pass the --yes check",
    )
    needle = "--skill shellui\n"
    check(needle in hidden_text, "hidden instructions have a skills command")
    for flag in ("-y", "--all"):
        flagged = hidden_text.replace(needle, f"--skill shellui {flag}\n", 1)
        check(
            yes_hits(
                {
                    "src/_includes/agent-instructions.txt": flagged,
                    "src/index.njk": index,
                    "src/llms.txt.njk": llms,
                    "_site/index.html": "<html></html>",
                }
            )
            == ["src/_includes/agent-instructions.txt"],
            f"{flag} should fail",
        )
    skill_y = "The skill-y name is not a flag.\n"
    check(FLAG_RE.search("skill-y") is None, "skill-y is not the -y flag")
    check(FLAG_RE.search("--all-skills") is None, "--all-skills is not --all")
    check(
        yes_hits(
            {
                "src/_includes/agent-instructions.txt": skill_y,
                "src/index.njk": skill_y,
                "src/llms.txt.njk": skill_y,
                "_site/index.html": skill_y,
            }
        )
        == [],
        "skill-y should pass",
    )
    for sample in (
        "'-y'",
        "-y;",
        "`--all`",
        "<code>cmd -y</code>",
        '"--all"',
        " -gy ",
        " -yg ",
        "&quot;-y&quot;",
        "-y&lt;/code&gt;",
        "&#34;--all&#34;",
    ):
        check(FLAG_RE.search(sample) is not None, f"token edge should catch {sample}")
    copied = with_flag_on_data_copy(index, "-y")
    code = re.search(r"<code[^>]*>npx skills@[^<]*</code>", copied)
    check(code is not None and "-y" not in code.group(0), "data-copy -y fixture should leave the code text clean")
    check(
        yes_hits(
            {
                "src/_includes/agent-instructions.txt": hidden_text,
                "src/index.njk": copied,
                "src/llms.txt.njk": llms,
                "_site/index.html": "<html></html>",
            }
        )
        == ["src/index.njk"],
        "a -y only on data-copy should fail",
    )
    coded = with_flag_in_code(index, "-y")
    skills_copy = re.search(r'data-copy="npx skills@[^"]*"', coded)
    check(skills_copy is not None and "-y" not in skills_copy.group(0), "code -y fixture should leave data-copy clean")
    check(
        yes_hits(
            {
                "src/_includes/agent-instructions.txt": hidden_text,
                "src/index.njk": coded,
                "src/llms.txt.njk": llms,
                "_site/index.html": "<html></html>",
            }
        )
        == ["src/index.njk"],
        "a -y only inside code should fail",
    )
    quoted_all = with_flag_on_data_copy(index, "--all")
    check(
        yes_hits(
            {
                "src/_includes/agent-instructions.txt": hidden_text,
                "src/index.njk": quoted_all,
                "src/llms.txt.njk": llms,
                "_site/index.html": "<html></html>",
            }
        )
        == ["src/index.njk"],
        "--all before a quote should fail",
    )
    global_gy = hidden_text.replace(" --skill shellui -g\n", " --skill shellui -gy\n", 1)
    check(global_gy != hidden_text, "hidden instructions have a global skills command")
    check(
        yes_hits(
            {
                "src/_includes/agent-instructions.txt": global_gy,
                "src/index.njk": index,
                "src/llms.txt.njk": llms,
                "_site/index.html": "<html></html>",
            }
        )
        == ["src/_includes/agent-instructions.txt"],
        "-gy on the global command should fail",
    )
    return problems


def check_workflows() -> list[str]:
    problems = []
    paths = sorted(WORKFLOWS.glob("*.yml")) + sorted(WORKFLOWS.glob("*.yaml"))
    if not paths:
        return ["no workflow files"]
    for path in paths:
        text = path.read_text()
        relative = path.relative_to(ROOT).as_posix()
        for problem in uses_problems(text):
            problems.append(f"{relative}: {problem}")
        for problem in write_outside_deploy(text):
            problems.append(f"{relative}: {problem}")
    ci = WORKFLOWS / "ci.yml"
    if not ci.is_file() or not has_contents_read(ci.read_text()):
        problems.append("ci.yml lacks permissions: contents: read")
    return problems


def check_tree() -> list[str]:
    problems = []
    files = {}
    for relative in YES_FILES:
        path = ROOT / relative
        if not path.is_file():
            problems.append(f"missing {relative}")
            continue
        files[relative] = path.read_text()
    if problems:
        return problems
    for relative in yes_hits(files):
        problems.append(f"unattended install flag in {relative}")
    problems.extend(
        skill_problems(
            files["src/_includes/agent-instructions.txt"],
            files["src/index.njk"],
            files["_site/index.html"],
        )
    )
    return problems


def main() -> int:
    problems = self_test()
    problems.extend(check_workflows())
    # Image and publish jobs check out the repo and run this before a site build.
    # The build job creates _site first, so the page check still runs there.
    if (ROOT / "_site/index.html").is_file():
        problems.extend(check_tree())
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
