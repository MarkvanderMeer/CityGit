import subprocess
import json 
import hashlib
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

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

def set_branch(head, refs):
    branch = head.read_text().strip().removeprefix("ref: refs/heads/") # 'main'
    return refs / "heads" / branch # Path to commit message

def get_commit_hash(branch):
    return (
        branch.read_text().strip() 
        if branch.exists() # First commit
        else None
    )

def set_hash(object):
    encoded = json.dumps(object).encode('utf-8')
    m = hashlib.new('sha1')
    m.update(encoded)
    return m.hexdigest()