"""Module with the commands that are run through the cjv cli."""

import datetime
import json
import shutil
from pathlib import Path

import networkx as nx
from colorama import Fore, Style, init

import cityjson.versioning as cjv
import cityjson.citymodel as cjm
import cityjson.storage as cjs
import helper_functions.utils as util
import helper_functions.storing as store
import helper_functions.writing as write
import helper_functions.graph as graph
#from cityjson.versioning import VersionedCityJSON, SimpleVersionDiff, VersionedCityObject

from cjio import cityjson
from deepdiff import DeepDiff, Delta

init()

class LogCommand:
    """Show the history reachable from refs in a local CJV repository."""

    def __init__(self, repository, refs, graph=False):
        self._repo = Path(repository)
        self._refs = refs
        self._graph = graph

    def set_refs(self, refs):
        """Set the starting points for the history."""
        self._refs = refs

    def execute(self):
        """Resolve the requested refs and print their commit history."""
        refs = self._refs or ("HEAD",)
        try:
            head_id, head_ref = store.resolve_head(self._repo)
        except (FileNotFoundError, ValueError):
            if "HEAD" in refs:
                raise
            head_id, head_ref = None, None

        tips = (head_id if ref == "HEAD" else store.resolve_ref(self._repo, ref)
                for ref in refs)
        commit_ids = (tip for tip in tips if tip is not None)
        commits = graph.ordered_history(self._repo / "objects", commit_ids)
        graph.print_history(commits, self._graph, head_id=head_id, head_ref=head_ref)


class CommitCommand:
    """Class that implements the commit command."""

    def __init__(self, parent_commit, new_citymodel,objects, author, message):
        self._commit = parent_commit
        self._new_citymodel = new_citymodel
        self._path = objects
        self._author = author
        self._message = message

    def execute(self):

        parent_commit_name = self._commit
        new_citymodel = self._new_citymodel

        new_version = cjv.Version()

        # Get old version
        retrieval = RetrieveCommand(self._path)
        parent_commit = retrieval.commit(parent_commit_name)
        old_citymodel = []

        # Has parent
        if parent_commit_name is not None:
            for blob_name in parent_commit.data["objects"].values():
                blob = retrieval.blob_change_detection(blob_name)
                old_citymodel.append(blob)
            parent_mapping = parent_commit.data['objects']
            new_version.add_parent(parent_commit)
        else: # First commit
            parent_mapping = {}

        # Set new version info
        new_version.author = self._author
        new_version.date = datetime.datetime.now()
        new_version.message = self._message

        # Add all objects to new version
        for obj_id, obj in new_citymodel.cityobjects.items():
            new_object = cjv.VersionedCityObject(cjm.CityObject(obj, obj_id))
            new_version.add_cityobject(new_object)

        # Point child id's to parent id
        new_version.remap_versioned_objects

        # Make temp file to retrieve data
        with store.open_cityjson_sequence(new_citymodel) as sequence:
            header = json.loads(next(sequence))
            new_features = [
                json.loads(line)
                for line in sequence
                if line.strip()
            ]

        source = {obj["id"]: obj for obj in old_citymodel}
        dest = {obj["id"]: obj for obj in new_features}

        changes = cjv.ChangeDetection(source=source,
                                      dest=dest,
                                      source_map=parent_mapping,
                                      dest_map=new_version.versioned_objects_mapping,
                                      header=header,
                                      objects=self._path)

        result = changes.geometry_changes()

        if (len(result.added) == 0 and
                len(result.removed) == 0 and
                len(result.changed) == 0):
            print("Nothing changed! Skipping this...")
            return None, None

        # In case hash changes while there is no change.
        for unchanged in list(result.unchanged.keys()):
            if parent_mapping[unchanged] != new_version.versioned_objects_mapping[unchanged]:
                new_version.change_versioned_object(unchanged, parent_mapping[unchanged])
                new_version.change_versioned_object(unchanged+'-0', parent_mapping[unchanged])

        result.print()

        # Deal with branches 
        #if (vers.is_branch(self._ref) or
        #        len(vers.versions) == 1):
        #    print("Updating {branch} to {id}".format(branch=self._ref,
        #                                             id=new_version.name))
        #    vers.set_branch(self._ref, new_version)

        return new_version, result


class StoreCommand:
    """Class that implements storing a CityJSON file to the local storage."""

    def __init__(self, citymodel, changes, objects, version):
        self._citymodel = citymodel
        self._changes = changes
        self._objects = objects 
        self._version = version

    def blob(self, output_dir):
        """Executes the store command."""

        cm = self._citymodel

        transform = cm.coordinates_transformer.data
        cm["transform"]["translate"] = transform[0]
        cm["transform"]["scale"] = transform[1]

        removed = self._changes.removed
        unchanged = self._changes.unchanged

        removed_buildings = list(removed.keys()) + list(unchanged.keys())

        for building_id in removed_buildings:
            if building_id in cm.cityobjects.keys():
                cm.cityobjects.delete(building_id)

        mapping = self._version.versioned_objects_mapping

        # Splits all CityJSONSequence features into separate files
        with store.open_cityjson_sequence(cm) as sequence:

            first_line = sequence.readline()
            data = json.loads(first_line)

            blob = cjs.BlobObject(data=data, name="metadata")

            meta_id = blob.id

            compressed = blob.encode()

            out_file_binary = write.set_dir(output_dir, meta_id)

            if not out_file_binary.exists():
                print(f"Storing {blob.name} in {blob.id}")
                blob.write_binary(file=out_file_binary, data=compressed)

            # Iterate over hash name and compressions
            for line in sequence:
                data = json.loads(line)
                name = data["id"]
                if name in cm.cityobjects.keys():
                    blob = cjs.BlobObject(data=data, name=name, id=mapping[name])

                    blob.write_meta(meta_id)

                    compressed = blob.encode()

                    out_file_binary = write.set_dir(output_dir, blob.id)

                    if not out_file_binary.exists():
                        print(f"Storing {blob.name} in {blob.id}")
                        blob.write_binary(out_file_binary, compressed)
            
    def tree(self, output_dir):
        mapping = self._version.versioned_objects_mapping

        tree = cjs.TreeObject(mapping)

        compressed = tree.encode()

        out_file_binary = write.set_dir(output_dir, tree.name)

        if not out_file_binary.exists():
            print(f"Storing tree in {tree.name}")
            tree.write_binary(out_file_binary, compressed)

        return tree.name

    def commit(self,output_dir, tree):
        version = self._version

        commit = cjs.CommitObject(version=version.data, tree=tree)

        commit.switch_tree

        compressed = commit.encode()

        out_file_binary = write.set_dir(output_dir, commit.name)

        if not out_file_binary.exists():
            print(f"Storing commit in {commit.name}")
            commit.write_binary(out_file_binary, compressed)

        return commit.name
        
    def execute(self):
        with store.storage_transaction(self._objects) as output_dir:
            
            self.blob(output_dir)

            tree = self.tree(output_dir)

            commit_name = self.commit(output_dir,tree)  

        return commit_name


class RetrieveCommand:
    """Class that implements retrieving versioned cityobjects from local storage."""

    def __init__(self, objects):
        self._objects = objects

    #TODO: Change the retrieval of blob 
    def blob(self, output_file, mapping):

        path = self._objects
        temp_path = Path("datasets/buildings/temporary")
        temp_path_2 = Path("datasets/buildings/temporary2")
        
        output = Path(output_file)

        # Make output dir for new features
        temp_path.mkdir(parents=True, exist_ok=True)
        temp_path_2.mkdir(parents=True, exist_ok=True)

        properties_hashes = []
        
        for building, hash in mapping.items():

            file_path = path / f"{hash}.blob"

            decompressed = util.read_data(file_path)

            json_object_str = decompressed.decode("utf-8")

            json_object = json.loads(json_object_str)

            properties_hash = json_object["properties_hash"]

            property_path = temp_path / f"{properties_hash}.jsonl"

            # Create separate output file per property
            if properties_hash not in properties_hashes:
                properties_hashes.append(properties_hash)

                file_path = path / f"{properties_hash}.blob"

                property_object = util.read_data(file_path)

                json_property = property_object.decode("utf-8")

                with open(property_path, "w") as f:
                    f.write(json_property + "\n")
                
                print(f"New property file written at {property_path}")

            with open(property_path, "a") as f:
                    f.write(json_object_str + "\n")
            print(f"Written file {building} & {hash}")

        #TODO: Delete temp dir after info is loaded.

        for property_hash in properties_hashes:

            file_path = temp_path / property_hash

            file_path_2 = temp_path_2 / properties_hash

            input = (file_path).with_suffix(".jsonl")

            temp_output = (file_path_2).with_suffix(".json")

            print("input location {input}".format(input=input))
            print("output location {temp_output}".format(temp_output=temp_output))

            cjseq = cjs.SequencesToCityJSON(
                input_file = input, 
                output_file = temp_output
            )
            cjseq.convert()

            print("Succesfully converted {jsonl} to {json}!".format(jsonl=file_path,
                                                                    json=temp_output))

        files = sorted(temp_path_2.glob("*.json"))  
        print(files[0])

        # Merge results if needed
        if len(properties_hashes) > 1:
            
            while len(files) > 1:

                file1 = files[0]
                file2 = files[1]

                with open(file1, "r") as f:
                    cm1 = cityjson.reader(f)

                with open(file2, "r") as f:
                    cm2 = cityjson.reader(f)

                cm1.merge([cm2])

                print("Succesfully merged cm1 and cm2")

                files = sorted(temp_path.glob("*.json"))

        new_path = files[0].rename(files[0].with_name(output.name))

        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(new_path, output.parent)

    def blob_change_detection(self,name):

        blob_object = write.read_object(self._objects, name)

        print(f"Blob object retrieved: {blob_object["id"]}\n")

        return blob_object

    def tree(self, name):

        tree_object = write.read_object(self._objects, name)

        print(f"Tree object retrieved: {tree_object}\n")

        return tree_object

    def commit(self, name):
        if name is not None:
            
            commit_object = write.read_object(self._objects, name)

            tree_id = commit_object['objects']

            objects = self.tree(tree_id)

            commit_object["objects"] = objects

            commit_object = cjs.CommitObject(version=commit_object, tree=tree_id, name=name)

            print(f"Commit object retrieved: {commit_object}\n")
            
            return commit_object
        else:
            version = {}
            tree = ""
            name = ""
            return cjs.CommitObject(version,tree,name)

    def execute(self):
        #run blob command
        self.blob

        # run tree command
        self.tree

        # run commit command
        self.commit


class BranchCommand:
    """Create and list local branch refs."""

    def __init__(self, repository, branch_name, ref="HEAD"):
        self._repo = Path(repository)
        self._branch_name = branch_name
        self._ref = ref

    def set_ref(self, ref):
        """Set the starting ref for the new branch."""
        self._ref = ref

    @staticmethod
    def list_branches(repository):
        """Return local branch names and whether each is the current branch."""
        repository = Path(repository)
        _, head_ref = store.resolve_head(repository)
        heads = repository / "refs" / "heads"
        names = []
        for path in heads.rglob("*"):
            relative = path.relative_to(heads)
            if path.is_file() and not any(part.startswith(".") for part in relative.parts):
                names.append(relative.as_posix())
        return [(name, head_ref == f"refs/heads/{name}") for name in sorted(names)]

    def execute(self):
        """Create a branch at an existing commit and return its ID."""
        path = store.branch_path(self._repo, self._branch_name)
        commit_id = store.resolve_ref(self._repo, self._ref)
        if commit_id is None:
            raise ValueError("HEAD has no commits yet.")
        store.read_commit(self._repo / "objects", commit_id)
        try:
            store.write_new_ref(path, commit_id)
        except (FileExistsError, NotADirectoryError) as error:
            raise ValueError(
                f"Branch '{self._branch_name}' already exists or conflicts with another branch."
            ) from error
        return commit_id


class BranchDeleteCommand:
    """Delete a local branch ref."""

    def __init__(self, repository, branch_name):
        self._repo = Path(repository)
        self._branch_name = branch_name

    def execute(self):
        """Remove the branch ref and clean up empty ref directories."""
        path = store.branch_path(self._repo, self._branch_name)
        _, head_ref = store.resolve_head(self._repo)
        if head_ref == f"refs/heads/{self._branch_name}":
            raise ValueError(f"Cannot delete the current branch '{self._branch_name}'.")
        if not path.is_file():
            raise ValueError(f"Branch '{self._branch_name}' does not exist.")

        # A case-insensitive filesystem can resolve another spelling to the current branch.
        if head_ref and head_ref.startswith("refs/heads/"):
            active_path = self._repo / head_ref
            if active_path.is_file() and path.samefile(active_path):
                raise ValueError(f"Cannot delete the current branch '{self._branch_name}'.")

        path.unlink()
        heads = self._repo / "refs" / "heads"
        parent = path.parent
        while parent != heads:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent


class SwitchCommand:
    """Set HEAD to a local branch, optionally creating it first."""

    def __init__(self, repository, branch_name, *, create=False, ref=None):
        self._repo = Path(repository)
        self._branch_name = branch_name
        self._create = create
        self._ref = ref

    def execute(self):
        if not self._create and self._ref is not None:
            raise ValueError("A starting ref requires --create.")

        with store.update_head(self._repo, self._branch_name):
            if self._create:
                start_ref = "HEAD" if self._ref is None else self._ref
                BranchCommand(self._repo, self._branch_name, start_ref).execute()
            else:
                branch = store.branch_path(self._repo, self._branch_name)
                commit_id = store.get_commit_hash(branch) if branch.is_file() else None
                if commit_id is None:
                    raise ValueError(f"Branch '{self._branch_name}' does not exist.")
                store.read_commit(self._repo / "objects", commit_id)


class TagCommand:
    """Create a lightweight or annotated tag for an existing commit."""

    def __init__(self, repository, tag_name, ref="HEAD", *, annotate=False, message=None):
        self._repo = Path(repository)
        self._tag_name = tag_name
        self._ref = ref
        self._annotate = annotate
        self._message = message

    def execute(self):
        """Write the tag ref and return the tagged commit ID."""
        if self._annotate and (self._message is None or not self._message.strip()):
            raise ValueError("An annotated tag requires a message (-m).")
        if not self._annotate and self._message is not None:
            raise ValueError("A tag message requires --annotate.")

        path = store.tag_path(self._repo, self._tag_name)
        if path.exists():
            raise ValueError(f"Tag '{self._tag_name}' already exists.")

        objects = self._repo / "objects"
        commit_id = store.resolve_ref(self._repo, self._ref)
        if commit_id is None:
            raise ValueError("HEAD has no commits yet.")
        store.read_commit(objects, commit_id)

        object_id = commit_id
        if self._annotate:
            tag = {
                "type": "tag",
                "tag": self._tag_name,
                "object": commit_id,
                "message": self._message,
                "date": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
            object_id = store.write_tag_object(objects, tag)

        try:
            store.write_new_ref(path, object_id)
        except (FileExistsError, NotADirectoryError) as error:
            raise ValueError(
                f"Tag '{self._tag_name}' already exists or conflicts with another tag."
            ) from error
        return commit_id


class MergeBranchesCommand:
    """Class that merges two branches"""

    def __init__(self, citymodel: 'VersionedCityJSON', source_branch, dest_branch, author, output):
        self._citymodel = citymodel
        self._source_branch = source_branch
        self._dest_branch = dest_branch
        self._author = author
        self._output_file = output

    @staticmethod
    def is_conflict(diff1: DeepDiff, diff2: DeepDiff) -> bool:
        """Returns true if the two diffs are actually conflicting"""
        paths1 = set([path for cat in diff1.to_dict() for path in diff1[cat]])
        paths2 = set([path for cat in diff2.to_dict() for path in diff2[cat]])

        return len(paths1.intersection(paths2)) > 0

    def execute(self):
        """Executers the merge command."""
        vcm = self._citymodel
        source_branch = self._source_branch
        dest_branch = self._dest_branch

        source_version = vcm.versioning.get_version(source_branch)
        dest_version = vcm.versioning.get_version(dest_branch)

        if source_version.name == dest_version.name:
            print("This is the same version. Nothing to do here...")
            return

        # Build a DAG that contains the two given refs
        history = History(vcm)
        history.add_versions(source_version.name)
        history.add_versions(dest_version.name)

        dag = history.dag

        if dest_version.name in nx.ancestors(dag, source_version.name):
            print("{dest_ref} is earlier than {source_ref}! "
                  "Can't do this.".format(dest_ref=dest_branch,
                                          source_ref=source_branch))
            return

        common_ancestor = nx.lowest_common_ancestor(dag,
                                                    source_version.name,
                                                    dest_version.name)

        print("Common ancestor: {}".format(common_ancestor))

        ancestor_version = vcm.versioning.get_version(common_ancestor)

        diff = SimpleVersionDiff(ancestor_version, source_version)
        source_changes = diff.compute()

        diff = SimpleVersionDiff(ancestor_version, dest_version)
        dest_changes = diff.compute()

        source_ids_changed = (set(k for k in source_changes.changed)
                              .union(set(k for k in source_changes.added))
                              .union(set(k for k in source_changes.removed)))
        dest_ids_changed = (set(k for k in dest_changes.changed)
                            .union(set(k for k in dest_changes.added))
                            .union(set(k for k in dest_changes.removed)))

        # Compute candidate conflicts
        conflicts = source_ids_changed.intersection(dest_ids_changed)

        # Remove changes that aren't conflicts
        both_changed = (set(k for k in source_changes.changed)
                        .intersection(set(k for k in dest_changes.changed)))

        resolved = {}
        for co_id in both_changed:
            common_obj = source_changes.changed[co_id]["source"].data
            left_dest = source_changes.changed[co_id]["dest"].data
            right_dest = dest_changes.changed[co_id]["dest"].data

            left_diff = DeepDiff(common_obj, left_dest)
            right_diff = DeepDiff(common_obj, right_dest)

            if not self.is_conflict(left_diff, right_diff):
                # print(f"Conflicts on {co_id} can be resolved...")
                conflicts.remove(co_id)

                delta = Delta(left_diff)
                new_obj = common_obj + delta

                delta = Delta(right_diff)
                new_obj = new_obj + delta

                new_versioned_obj = VersionedCityObject(cjm.CityObject(new_obj, name=co_id))
                resolved[co_id] = new_versioned_obj

        if len(conflicts) > 0:
            print("There are conflicts!")

            for c in conflicts:
                print(f"- {c}")
            print("Forgive me for not being able to resolve them right now...")
            return

        new_version = cjv.Version(vcm.versioning, {
            "author": self._author,
            "date": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "message": "Merge {} to {}".format(source_branch, dest_branch),
            "parents": [source_version.name, dest_version.name],
            "objects": {}
        })

        objects = (set(k for k in source_version.versioned_objects)
                   .intersection(set(k for k in dest_version.versioned_objects)))

        for obj in objects:
            new_version.add_cityobject(obj)

        for co_id, obj in source_changes.changed.items():
            if not co_id in resolved:
                new_version.add_cityobject(obj["dest"])
        for co_id, obj in dest_changes.changed.items():
            if not co_id in resolved:
                new_version.add_cityobject(obj["dest"])
        for obj in source_changes.added.values():
            new_version.add_cityobject(obj)
        for obj in dest_changes.added.values():
            new_version.add_cityobject(obj)
        
        for obj in resolved.values():
            new_version.add_cityobject(obj)

        new_version.name = new_version.hash()
        vcm.versioning.add_version(new_version)

        if vcm.versioning.is_branch(dest_branch):
            print("Moving {} to {}".format(dest_branch, new_version.name))
            vcm.versioning.set_branch(dest_branch, new_version)

        print("Saving to {0}...".format(self._output_file))
        vcm.save(self._output_file)


class DiffCommand:
    """Compare the CityObject entries of two stored commits."""

    def __init__(self, repository, dest_ref, source_ref):
        self._repo = Path(repository)
        self._dest_ref = dest_ref
        self._source_ref = source_ref

    def execute(self):
        """Print and return the changes from source to destination."""
        dest_id = store.resolve_ref(self._repo, self._dest_ref)
        source_id = store.resolve_ref(self._repo, self._source_ref)
        if dest_id is None or source_id is None:
            raise ValueError("HEAD has no commits yet.")

        objects = self._repo / "objects"
        source_commit = store.read_commit(objects, source_id)
        dest_commit = source_commit if dest_id == source_id else store.read_commit(objects, dest_id)
        source_tree = source_commit["objects"]
        dest_tree = dest_commit["objects"]
        source = store.read_tree(objects, source_tree)
        dest = source if dest_tree == source_tree else store.read_tree(objects, dest_tree)

        result = cjv.VersionsDiffResult()
        for object_id in sorted(source.keys() | dest.keys()):
            old_hash = source.get(object_id)
            new_hash = dest.get(object_id)
            if old_hash is None:
                result.added[object_id] = new_hash
            elif new_hash is None:
                result.removed[object_id] = old_hash
            elif old_hash != new_hash:
                result.changed[object_id] = {"source": old_hash, "dest": new_hash}
            else:
                result.unchanged[object_id] = old_hash

        color = Fore.YELLOW
        reset = Style.RESET_ALL
        print(f"Changes from {color}{source_id}{reset} to {color}{dest_id}{reset}")
        if result.added or result.removed or result.changed:
            result.print()
        else:
            print("No changes.")
        return result
