"""Check each reported commit locally for one parent Verify repository."""

import argparse
import json
from pathlib import Path
import re
import subprocess
from typing import Literal, NamedTuple
from urllib.parse import urlsplit

UnknownReason = Literal["shallow", "grafted", "missing_object", "git_error"]


def _commit(value: str) -> str:
    if not re.fullmatch("[0-9a-fA-F]{40}", value):
        raise argparse.ArgumentTypeError("Expected a full Git commit SHA.")
    return value.lower()


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "--no-replace-objects", *args],
        cwd=repo,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def _history_limit(repo: Path) -> UnknownReason | None:
    paths = _git(
        repo, "rev-parse", "--git-path", "info/grafts", "--git-path", "shallow"
    )
    if paths.returncode:
        return "git_error"
    grafts, shallow = paths.stdout.splitlines()
    if (repo / grafts).exists():
        return "grafted"
    if (repo / shallow).exists():
        return "shallow"
    return None


def _ancestry(
    repo: Path, pick: str, reported: str, limit: UnknownReason | None
) -> tuple[Literal["contained", "not_contained", "unknown"], UnknownReason | None]:
    if limit:
        return "unknown", limit
    status = _git(repo, "merge-base", "--is-ancestor", reported, pick).returncode
    if status == 0:
        return "contained", None
    if status == 1:
        return "not_contained", None
    return "unknown", "missing_object"


class _RemoteAddress(NamedTuple):
    repository: dict[str, str]
    ssh_user: str | None
    is_ssh: bool


def _remote_repository(url: str) -> _RemoteAddress | None:
    from tsp_code_model import HelperError, parse_repository

    try:
        if "://" in url:
            parsed = urlsplit(url)
            if parsed.scheme.casefold() == "file" or not parsed.hostname:
                return None
            address = f"{parsed.hostname}{parsed.path}"
            is_ssh = parsed.scheme.casefold() == "ssh"
            user = parsed.username if is_ssh else None
        else:
            match = re.fullmatch(r"(?:([^@/:]+)@)?([^@/:]+):(.+)", url)
            if not match:
                return None
            address = f"{match[2]}/{match[3]}"
            is_ssh = True
            user = match[1]
        return _RemoteAddress(parse_repository(address), user, is_ssh)
    except (HelperError, ValueError):
        return None


def _repository_path(repository: dict[str, str]) -> str:
    return f"{repository['owner']}/{repository['name']}".casefold()


def _ssh_alias_matches(repo: Path, host: str, user: str | None, target: str) -> bool:
    if host.startswith("-"):
        return False
    login = ["-l", user] if user else []
    try:
        config = subprocess.run(
            ["ssh", "-G", *login, "--", host],
            cwd=repo,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=True,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False
    for line in config.stdout.splitlines():
        match line.split():
            case ["hostname", hostname]:
                return hostname.casefold() == target.casefold()
    return False


def _landing_remote(repo: Path, repository: dict[str, str]) -> str | None:
    target = _repository_path(repository)
    aliases = []
    fallback = None
    remotes = _git(repo, "remote").stdout.splitlines()
    for name in sorted(remotes, key=lambda name: name != "origin"):
        url = _git(repo, "remote", "get-url", "--", name)
        if url.returncode:
            continue
        parsed = _remote_repository(url.stdout.strip())
        if parsed is None:
            if name == "origin":
                fallback = name
            continue
        remote = parsed.repository
        if _repository_path(remote) == target:
            if remote["host"].casefold() == repository["host"].casefold():
                return name
            if parsed.is_ssh:
                aliases.append((name, remote["host"], parsed.ssh_user))
    for name, host, user in aliases:
        if _ssh_alias_matches(repo, host, user, repository["host"]):
            return name
    return fallback


def _landing_tip(repo: Path, remote: str, line: str) -> tuple[str, str | None]:
    ref = f"refs/remotes/{remote}/{line}"
    fetched = _git(repo, "fetch", "--", remote, f"+refs/heads/{line}:{ref}")
    tip = _git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
    sha = tip.stdout.strip()
    resolved = sha if not tip.returncode and re.fullmatch("[0-9a-f]{40}", sha) else None
    source = (
        "unavailable" if not resolved else "local" if fetched.returncode else "fetched"
    )
    return source, resolved


def _landing(repo: Path, line: str, repository: dict[str, str]) -> None:
    if (
        line.startswith("-")
        or _git(repo, "check-ref-format", f"refs/heads/{line}").returncode
    ):
        raise ValueError("Expected a Git branch name.")
    remote = _landing_remote(repo, repository)
    if remote is None:
        remote, source, resolved = "none", "no_matching_remote", None
    else:
        source, resolved = _landing_tip(repo, remote, line)
    print(
        json.dumps(
            dict(
                repository=repository,
                landing_line=line,
                remote=remote,
                source=source,
                resolved_sha=resolved,
            )
        )
    )


def main() -> None:
    from tsp_code_model import HelperError, parse_repository

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--repository", required=True, metavar="host/owner/name")
    pick = parser.add_mutually_exclusive_group(required=True)
    pick.add_argument("--revision", type=_commit)
    pick.add_argument("--landing-line")
    parser.add_argument("--reported", type=_commit, nargs="+")
    args = parser.parse_args()
    try:
        repository = parse_repository(args.repository)
    except HelperError as exc:
        parser.error(exc.message)
    if args.landing_line is not None:
        if args.reported:
            parser.error("Check ancestry separately with --revision and --reported.")
        try:
            _landing(args.repo, args.landing_line, repository)
        except ValueError as exc:
            parser.error(str(exc))
        return
    if not args.reported:
        parser.error("Supply --reported with --revision.")
    limit = _history_limit(args.repo)
    results = []
    for sha in dict.fromkeys(args.reported):
        result, reason = _ancestry(args.repo, args.revision, sha, limit)
        results.append(
            dict(
                repository=repository,
                picked_sha=args.revision,
                reported_sha=sha,
                result=result,
                reason=reason,
            )
        )
    print(json.dumps(results))


if __name__ == "__main__":
    main()
