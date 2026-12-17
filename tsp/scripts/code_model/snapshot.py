"""Read bounded commit objects without consulting worktree contents."""

import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


class HelperError(RuntimeError):
    """An actionable error safe to show without a traceback."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def child_env() -> dict[str, str]:
    return {
        "PATH": os.environ["PATH"],
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
    }


def bounded_command(command: list[str], repo: Path, data: bytes, limit: int) -> bytes:
    with tempfile.TemporaryFile() as output:
        try:
            subprocess.run(
                command,
                cwd=repo,
                input=data,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=90,
                check=True,
                env=child_env(),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise HelperError(
                "READ_FAILED",
                "Could not read the complete committed inputs. Check the repository and full commit SHA.",
            ) from exc
        if output.tell() > limit:
            raise HelperError(
                "INPUT_LIMIT", "The committed inputs exceed the extraction limit."
            )
        output.seek(0)
        return output.read()


@dataclass(frozen=True)
class Snapshot:
    root: Path
    entries: dict[str, str]
    blocked: frozenset[str]

    @classmethod
    def open(cls, repo: Path, revision: str) -> "Snapshot":
        def git(*args: str) -> bytes:
            return bounded_command(["git", *args], repo, b"", 32 << 20)

        if (
            git("rev-parse", "--verify", revision).strip() != revision.encode()
            or git("cat-file", "-t", revision) != b"commit\n"
        ):
            raise HelperError("INVALID_REVISION", "Use a full commit SHA.")
        root = Path(
            os.fsdecode(git("rev-parse", "--show-toplevel").removesuffix(b"\n"))
        )
        entries = {}
        blocked = set()
        for line in git("ls-tree", "--full-tree", "-rz", revision).split(b"\0"):
            if not line:
                continue
            meta, path = line.decode().split("\t", 1)
            mode, _, oid = meta.split()
            if (
                any(part in ("", ".", "..") for part in path.split("/"))
                or "\\" in path
                or path in entries
                or path in blocked
            ):
                raise HelperError(
                    "UNSAFE_INPUT", "The commit contains an ambiguous or unsafe path."
                )
            if mode in ("100644", "100755"):
                entries[path] = oid
            else:
                blocked.add(path)
            if len(entries) + len(blocked) > 250000:
                raise HelperError("INPUT_LIMIT", "The repository has too many files.")
        return cls(root, entries, frozenset(blocked))

    def regular(self, path: str) -> bool:
        if any(p.as_posix() in self.blocked for p in (Path(path), *Path(path).parents)):
            raise HelperError(
                "UNSAFE_INPUT",
                "Use committed regular files instead of links or submodules.",
            )
        return path in self.entries

    def read(self, paths: list[str]) -> dict[str, bytes]:
        if len(paths) > 20000:
            raise HelperError("INPUT_LIMIT", "The selection has too many files.")
        ids = [self.entries[path] for path in paths]
        data = ("\n".join(ids) + "\n").encode()
        sizes = bounded_command(
            ["git", "cat-file", "--batch-check=%(objectsize)"], self.root, data, 1 << 20
        ).splitlines()
        if len(sizes) != len(ids) or not all(n.isdigit() for n in sizes):
            raise HelperError(
                "MISSING_OBJECT", "Fetch the missing Git objects before extracting."
            )
        if sum(map(int, sizes)) > 128 << 20 or any(int(n) > 32 << 20 for n in sizes):
            raise HelperError(
                "INPUT_LIMIT", "The selected Git blobs exceed the extraction limit."
            )
        result = bounded_command(
            ["git", "cat-file", "--batch"], self.root, data, 132 << 20
        )
        blobs = {}
        offset = 0
        for path, oid, size in zip(paths, ids, sizes, strict=True):
            header = oid.encode() + b" blob " + size + b"\n"
            if not result.startswith(header, offset):
                raise HelperError(
                    "MISSING_OBJECT",
                    "Fetch the complete Git objects before extracting.",
                )
            start = offset + len(header)
            offset = start + int(size) + 1
            blobs[path] = result[start : offset - 1]
        return blobs
