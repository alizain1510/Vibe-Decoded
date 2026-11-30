"""Test 12: container and CI files.

Dockerfiles that run as root, use a "latest" (or missing) base image tag, put secrets in ENV or
ARG, or pipe a download straight into a shell; the same download-to-shell pattern in CI files,
docker-compose files, and shell scripts; and privileged containers in compose files.
"""

from __future__ import annotations

import re
from typing import Any

from app.analyzer.security.base import NotRun, SecurityProject, SourceFile, TestInfo, is_placeholder, make_finding

DOCKERFILE = re.compile(r"^(Dockerfile|Containerfile)([.-][\w.-]+)?$|.+\.(dockerfile|Dockerfile)$")
CI_FILE = re.compile(r"(^|/)(\.github/workflows/[^/]+\.ya?ml|\.gitlab-ci\.ya?ml|azure-pipelines\.ya?ml|Jenkinsfile|\.circleci/config\.ya?ml|"
                     r"bitbucket-pipelines\.ya?ml|docker-compose[\w.-]*\.ya?ml|compose\.ya?ml|[^/]+\.sh)$")
CURL_PIPE = re.compile(r"\b(curl|wget)\b[^|;&\n]*\|\s*(sudo\s+)?(ba|z|da|k)?sh\b|\b(curl|wget)\b[^|;&\n]*\|\s*(sudo\s+)?python[0-9.]*\b")
SECRET_VAR = re.compile(r"(?i)(passw(or)?d|pwd|secret|token|api_?key|access_?key|private_?key|credentials?)")

ROOT_TEXT = dict(
    cwe="CWE-250", owasp="A05",
    why="A process running as root inside the container has full control of it, and any escape bug gives root on the host.",
    fix="Create an unprivileged user in the image and switch to it with USER before the app starts.",
    safe_example="RUN useradd --create-home app\nUSER app",
)
TAG_TEXT = dict(
    cwe="CWE-1357", owasp="A08",
    why="\"latest\" changes whenever the image is republished, so builds are not reproducible and can silently pick up a broken or compromised image.",
    fix="Pin the base image to a specific version, ideally with its digest.",
    safe_example="FROM python:3.11.9-slim@sha256:<digest>",
)
ENV_TEXT = dict(
    cwe="CWE-798", owasp="A05",
    why="ENV and ARG values are stored in the image layers and history, so anyone who can pull the image can read them.",
    fix="Pass secrets at runtime (environment from the orchestrator, or Docker build secrets with --mount=type=secret).",
    safe_example="RUN --mount=type=secret,id=npm_token NPM_TOKEN=$(cat /run/secrets/npm_token) npm ci",
)
PIPE_TEXT = dict(
    cwe="CWE-494", owasp="A08",
    why="Piping a download straight into a shell runs whatever the server returns, with no check that it is the script you expect.",
    fix="Download the file, verify its checksum or signature, then run it, or install the tool from a package manager.",
    safe_example="curl -fsSLo install.sh https://example.com/install.sh\necho \"<sha256>  install.sh\" | sha256sum -c -\nsh install.sh",
)


def is_container_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return bool(DOCKERFILE.match(name) or CI_FILE.search(path))


def _instructions(f: SourceFile) -> list[tuple[int, int, str, str]]:
    """(start, end, INSTRUCTION, arguments), joining lines continued with a backslash."""
    out = []
    start, parts = None, []
    for n, raw in enumerate(f.lines, start=1):
        line = raw.rstrip()
        if start is None:
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            start = n
        cont = line.endswith(chr(92))
        parts.append(line[:-1] if cont else line)
        if not cont:
            text = " ".join(p.strip() for p in parts)
            word, _, rest = text.partition(" ")
            out.append((start, n, word.upper(), rest.strip()))
            start, parts = None, []
    return out


def run(project: SecurityProject) -> list[dict[str, Any]]:
    if not project.config_checked:
        raise NotRun("This project was uploaded before container and CI files were kept. Upload it again to run this test.")
    out: list[dict[str, Any]] = []
    for f in project.config_files:
        if DOCKERFILE.match(f.name):
            out += _dockerfile(f)
        elif CI_FILE.search(f.path):
            out += _ci(f)
    return out


def _dockerfile(f: SourceFile) -> list[dict[str, Any]]:
    out = []
    steps = _instructions(f)
    stages: list[str] = []
    last_from = None
    user_after_from = None
    for start, end, word, args in steps:
        if word == "FROM":
            tokens = args.split()
            image = next((t for t in tokens if not t.startswith("--")), "")
            alias = tokens[tokens.index("AS") + 1].lower() if "AS" in [t.upper() for t in tokens] and len(tokens) > 2 else None
            if alias is None:
                upper = [t.upper() for t in tokens]
                alias = tokens[upper.index("AS") + 1].lower() if "AS" in upper and upper.index("AS") + 1 < len(tokens) else None
            if image.lower() not in stages and image != "scratch" and "@sha256:" not in image and "$" not in image:
                tag = image.rsplit(":", 1)[1] if ":" in image.rsplit("/", 1)[-1] else None
                if tag is None or tag == "latest":
                    out.append(make_finding(
                        TEST, f, start, end, title="Base image without a fixed tag", severity="low", confidence="high",
                        explanation=f"Line {start} uses {image}" + (", which is the moving \"latest\" tag." if tag else " with no tag, which means \"latest\"."),
                        **TAG_TEXT,
                    ))
            if alias:
                stages.append(alias)
            last_from = (start, end, image)
            user_after_from = None
        elif word == "USER":
            user_after_from = args.split(":")[0].strip()
        elif word in ("ENV", "ARG"):
            for name, value in _pairs(args):
                if not SECRET_VAR.search(name):
                    continue
                has_value = bool(value) and not value.startswith("$") and not is_placeholder(value)
                if word == "ARG" and not value:
                    out.append(make_finding(
                        TEST, f, start, end, title=f"Secret passed as build argument {name}", severity="medium", confidence="medium",
                        explanation=f"ARG {name} on line {start} suggests a secret is passed at build time, which stays visible in the image history.",
                        **ENV_TEXT,
                    ))
                elif has_value:
                    out.append(make_finding(
                        TEST, f, start, end, title=f"Secret in {word} {name}", severity="high", confidence="high",
                        explanation=f"{word} {name} on line {start} sets a secret value ({value[:3]}...) in the image.",
                        secrets=[value], **ENV_TEXT,
                    ))
        elif word == "RUN" and CURL_PIPE.search(args):
            out.append(make_finding(TEST, f, start, end, title="Download piped into a shell", severity="medium", confidence="high",
                                    explanation=f"RUN on line {start} downloads a script and runs it immediately.", **PIPE_TEXT))
    if last_from and (user_after_from is None or user_after_from in ("root", "0")):
        start, end, image = last_from
        out.append(make_finding(
            TEST, f, start, end, title="Container runs as root", severity="medium", confidence="high",
            explanation=f"The final stage (FROM {image} on line {start}) never switches to another user"
                        + (" (USER is root)." if user_after_from else ", so the app runs as root."),
            **ROOT_TEXT,
        ))
    return out


def _pairs(args: str) -> list[tuple[str, str]]:
    """KEY=value pairs, or the legacy `ENV KEY value` form."""
    if "=" not in args.split(" ")[0]:
        name, _, value = args.partition(" ")
        return [(name.strip(), value.strip().strip("'\""))]
    return [(k, v.strip("'\"")) for k, v in re.findall(r"([A-Za-z_][\w]*)=(\"[^\"]*\"|'[^']*'|\S*)", args)]


def _ci(f: SourceFile) -> list[dict[str, Any]]:
    out = []
    for n, line in enumerate(f.lines, start=1):
        if line.lstrip().startswith("#"):
            continue
        if CURL_PIPE.search(line):
            out.append(make_finding(TEST, f, n, n, title="Download piped into a shell", severity="medium", confidence="high",
                                    explanation=f"Line {n} of {f.name} downloads a script and runs it immediately.", **PIPE_TEXT))
        elif re.search(r"^\s*privileged\s*:\s*true\b", line):
            out.append(make_finding(TEST, f, n, n, title="Privileged container", severity="high", confidence="high",
                                    explanation=f"Line {n} runs a container in privileged mode, which gives it almost full access to the host.",
                                    cwe="CWE-250", owasp="A05",
                                    why="A privileged container can load kernel modules and reach host devices, so a bug inside it compromises the host.",
                                    fix="Remove privileged: true and grant only the specific capabilities the service needs (cap_add).",
                                    safe_example="cap_add:\n  - NET_BIND_SERVICE"))
    return out


TEST = TestInfo(
    id="containers_ci",
    name="Container and CI files",
    checks="Dockerfiles running as root, \"latest\" or missing base image tags, secrets in ENV or ARG, curl or wget piped into a shell "
           "(also in CI, compose, and shell files), and privileged containers.",
    languages="Dockerfile, docker-compose, GitHub Actions, GitLab CI, and other CI files, shell scripts",
    run=run,
)
