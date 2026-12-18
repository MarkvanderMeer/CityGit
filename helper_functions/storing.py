import subprocess
import json 
import hashlib
import re
import shutil
import zlib
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from helper_functions.writing import compress_header, read_object, set_dir

_commit_id = re.compile(r"[0-9a-f]{40}")

def cityjson_to_sequence(input,output):
    with open(output, "w") as f:
        subprocess.run(
            ["cjseq", "cat", str(input)],
            stdout=f,
            check=True
        )

def sequence_to_cityjson(input, output):
    with open(output, "w") as f:
        subprocess.run(
            ["cjseq", "collect", str(input)],
            stdout=f,
            check=True
        )

@contextmanager
def open_cityjson_sequence(citymodel):
    with TemporaryDirectory(prefix="cjv-") as directory:
        input_path = Path(directory) / "model.json"
        sequence_path = input_path.with_suffix(".jsonl")
        citymodel.save(input_path)
        cityjson_to_sequence(input_path,sequence_path)

        with sequence_path.open(encoding="utf-8") as sequence:
            yield sequence

@contextmanager
def storage_transaction(storage_path):
    storage_path = Path(storage_path)
    storage_path.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix="cjv-") as directory:
        tmp_path = Path(directory)

        yield tmp_path

        # Only executed if no exception occurred
        for file in tmp_path.rglob("*"):
            if file.is_file():
                destination = storage_path / file.relative_to(tmp_path)

                destination.parent.mkdir(parents=True, exist_ok=True)

                if not destination.exists():
                    shutil.move(file, destination)

                    print(f"Stored ----> {destination}")

def _read_ref(path):
    return path.read_text(encoding="utf-8").strip()


def set_branch(head, refs):
    branch = _read_ref(head).removeprefix("ref: refs/heads/")
    return refs / "heads" / branch


def get_commit_hash(branch):
    try:
        return _read_ref(branch)
    except FileNotFoundError:
        return None


def branch_path(repository, name):
    """Return the ref path for a valid local branch name."""
    return _ref_path(repository / "refs" / "heads", name, "branch")


def tag_path(repository, name):
    """Return the ref path for a valid tag name."""
    return _ref_path(repository / "refs" / "tags", name, "tag")


def _ref_path(directory, name, kind):
    parts = name.split("/")
    if (
        name in {"@", "HEAD"}
        or name.startswith("-")
        or name.endswith(".")
        or ".." in name
        or "@{" in name
        or re.search(r"[\x00-\x20\x7f~^:?*\[\\]", name)
        or any(not part or part.startswith(".") or part.endswith(".lock") for part in parts)
    ):
        raise ValueError(f"Invalid {kind} name '{name}'.")

    path = directory.joinpath(*parts)
    if not path.resolve().is_relative_to(directory.resolve()):
        raise ValueError(f"Invalid {kind} name '{name}'.")
    return path


@contextmanager
def _staged_file(path, data):
    with TemporaryDirectory(dir=path.parent, prefix=".") as directory:
        staged = Path(directory) / "content"
        staged.write_bytes(data)
        yield staged


def write_new_ref(path, object_id):
    """Publish a complete ref without replacing an existing ref."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _staged_file(path, f"{object_id}\n".encode("utf-8")) as staged:
        path.hardlink_to(staged)


@contextmanager
def lock_branch(path):
    """Reserve a branch ref for an update or deletion."""
    lock = path.with_name(f".{path.name}.lock")
    try:
        lock.touch(exist_ok=False)
    except FileExistsError as error:
        raise ValueError(f"Branch ref '{path}' is being updated.") from error
    try:
        yield
    finally:
        lock.unlink()


@contextmanager
def checked_branches(expected):
    """Lock branch refs and verify they still point to the commits read by the caller."""
    with ExitStack() as locks:
        for path in sorted(expected):
            locks.enter_context(lock_branch(path))
            if get_commit_hash(path) != expected[path]:
                raise ValueError(f"Branch ref '{path}' changed. Review the current tips and retry.")
        yield


def replace_branch(path, commit_id):
    """Publish a complete ref while the caller holds its branch lock."""
    with _staged_file(path, f"{commit_id}\n".encode("utf-8")) as staged:
        staged.replace(path)


def write_object(objects, data):
    """Publish a content-addressed object and return its ID."""
    object_id = set_hash(data)
    path = set_dir(objects, object_id)
    if not path.exists():
        compressed = compress_header(json.dumps(data).encode("utf-8"))
        with _staged_file(path, compressed) as staged:
            try:
                path.hardlink_to(staged)
            except FileExistsError:
                # A concurrent write already published this content-addressed object.
                pass
    return object_id


def write_tag_object(objects, tag):
    """Store an annotated tag in the object database and return its ID."""
    return write_object(objects, tag)


@contextmanager
def update_head(repository, branch_name):
    """Replace HEAD with the branch ref after the caller succeeds."""
    head = repository / "HEAD"
    target = f"ref: refs/heads/{branch_name}\n".encode("utf-8")
    with _staged_file(head, target) as staged:
        yield
        staged.replace(head)


def _resolve_named_ref(repository, ref):
    if any(part in {"", ".", ".."} for part in ref.split("/")):
        raise ValueError(f"Invalid ref '{ref}'.")

    if ref.startswith(("refs/heads/", "refs/tags/")):
        candidates = (ref,)
    else:
        candidates = (f"refs/heads/{ref}", f"refs/tags/{ref}")

    for candidate in candidates:
        path = repository / candidate
        if path.is_file():
            object_id = get_commit_hash(path)
            if object_id is not None:
                if candidate.startswith("refs/tags/"):
                    return _tag_commit_id(repository / "objects", object_id)
                return object_id
    return None


def _tag_commit_id(objects, object_id):
    """Resolve a tag ref's stored object ID to the tagged commit ID."""
    data = _read_stored_object(objects, object_id, "tag target")
    if isinstance(data, dict) and data.get("type") == "tag":
        commit_id = data.get("object")
        if not isinstance(commit_id, str) or not _commit_id.fullmatch(commit_id):
            raise ValueError(f"Tag object '{object_id}' has an invalid commit ID.")
        return commit_id
    return object_id


def resolve_head(repository):
    """Return the commit ID and symbolic ref for HEAD."""
    head = _read_ref(repository / "HEAD")
    if head.startswith("ref: "):
        ref = head.removeprefix("ref: ")
        return _resolve_named_ref(repository, ref), ref
    return head, None


def resolve_ref(repository, ref):
    """Resolve HEAD, a branch, a tag, or a full commit ID."""
    if ref == "HEAD":
        commit_id, _ = resolve_head(repository)
        return commit_id

    if is_commit_id(ref):
        return ref

    commit_id = _resolve_named_ref(repository, ref)
    if commit_id is None:
        raise ValueError(f"Unknown ref '{ref}'.")
    return commit_id


def is_commit_id(value):
    """Return whether a string has the form of a full commit ID."""
    return _commit_id.fullmatch(value) is not None


def _read_stored_object(objects, object_id, kind):
    if not isinstance(object_id, str) or not _commit_id.fullmatch(object_id):
        raise ValueError(f"Invalid {kind} ID {object_id!r}.")
    try:
        return read_object(objects, object_id)
    except (OSError, ValueError, zlib.error) as error:
        raise ValueError(f"Cannot read {kind} '{object_id}': {error}") from error


def read_commit(objects, commit_id):
    """Read and validate a commit without loading its object tree."""
    commit = _read_stored_object(objects, commit_id, "commit")
    if not isinstance(commit, dict):
        raise ValueError(f"Object '{commit_id}' is not a valid commit.")

    fields = ("objects", "author", "date", "message")
    parents = commit.get("parents", [])
    if (
        not all(isinstance(commit.get(key), str) for key in fields)
        or not _commit_id.fullmatch(commit["objects"])
        or not isinstance(parents, list)
        or not all(isinstance(parent, str) and _commit_id.fullmatch(parent)
                   for parent in parents)
    ):
        raise ValueError(f"Object '{commit_id}' is not a valid commit.")
    return commit


def read_tree(objects, tree_id):
    """Read a tree's CityObject mapping without loading its blobs."""
    tree = _read_stored_object(objects, tree_id, "tree")
    if not isinstance(tree, dict) or not all(isinstance(value, str) for value in tree.values()):
        raise ValueError(f"Object '{tree_id}' is not a valid tree.")
    return tree


def set_hash(object):
    encoded = json.dumps(object).encode('utf-8')
    m = hashlib.new('sha1')
    m.update(encoded)
    return m.hexdigest()
