"""Module with the commands that are run through the cjv cli."""

import datetime
import json
import shutil
from pathlib import Path

import click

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
            click.echo("Nothing changed! Skipping this...")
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
                click.echo(f"Storing {blob.name} in {blob.id}")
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
                        click.echo(f"Storing {blob.name} in {blob.id}")
                        blob.write_binary(out_file_binary, compressed)
            
    def tree(self, output_dir):
        mapping = self._version.versioned_objects_mapping

        tree = cjs.TreeObject(mapping)

        compressed = tree.encode()

        out_file_binary = write.set_dir(output_dir, tree.name)

        if not out_file_binary.exists():
            click.echo(f"Storing tree in {tree.name}")
            tree.write_binary(out_file_binary, compressed)

        return tree.name

    def commit(self,output_dir, tree):
        version = self._version

        commit = cjs.CommitObject(version=version.data, tree=tree)

        commit.switch_tree

        compressed = commit.encode()

        out_file_binary = write.set_dir(output_dir, commit.name)

        if not out_file_binary.exists():
            click.echo(f"Storing commit in {commit.name}")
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
                
                click.echo(f"New property file written at {property_path}")

            with open(property_path, "a") as f:
                    f.write(json_object_str + "\n")
            click.echo(f"Written file {building} & {hash}")

        #TODO: Delete temp dir after info is loaded.

        for property_hash in properties_hashes:

            file_path = temp_path / property_hash

            file_path_2 = temp_path_2 / properties_hash

            input = (file_path).with_suffix(".jsonl")

            temp_output = (file_path_2).with_suffix(".json")

            click.echo("input location {input}".format(input=input))
            click.echo("output location {temp_output}".format(temp_output=temp_output))

            cjseq = cjs.SequencesToCityJSON(
                input_file = input, 
                output_file = temp_output
            )
            cjseq.convert()

            click.echo("Succesfully converted {jsonl} to {json}!".format(jsonl=file_path,
                                                                    json=temp_output))

        files = sorted(temp_path_2.glob("*.json"))  
        click.echo(files[0])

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

                click.echo("Succesfully merged cm1 and cm2")

                files = sorted(temp_path.glob("*.json"))

        new_path = files[0].rename(files[0].with_name(output.name))

        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(new_path, output.parent)

    def blob_change_detection(self,name):

        blob_object = write.read_object(self._objects, name)

        click.echo(f"Blob object retrieved: {blob_object["id"]}\n")

        return blob_object

    def tree(self, name):

        tree_object = write.read_object(self._objects, name)

        click.echo(f"Tree object retrieved: {tree_object}\n")

        return tree_object

    def commit(self, name):
        if name is not None:
            
            commit_object = write.read_object(self._objects, name)

            tree_id = commit_object['objects']

            objects = self.tree(tree_id)

            commit_object["objects"] = objects

            commit_object = cjs.CommitObject(version=commit_object, tree=tree_id, name=name)

            click.echo(f"Commit object retrieved: {commit_object}\n")
            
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

        with store.lock_branch(path):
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
    """Merge a commit into a local branch using stored feature hashes."""

    def __init__(self, repository, source, dest_branch, *, author=None, resolutions=(),
                 expected_tips=None):
        self._repo = Path(repository)
        self._source = source
        self._dest_branch = dest_branch
        self._author = author
        self._resolutions = resolutions
        self._expected_tips = expected_tips

    @staticmethod
    def _merge_base(dag, source_id, dest_id):
        # Edges point from a commit to its parents.
        common = nx.descendants(dag, source_id) & nx.descendants(dag, dest_id)
        bases = [commit_id for commit_id in common
                 if not any(child in common for child in dag.predecessors(commit_id))]
        if not bases:
            raise ValueError("The branches have no common ancestor.")
        if len(bases) > 1:
            raise ValueError(f"Multiple merge bases: {', '.join(sorted(bases))}.")
        return bases[0]

    @staticmethod
    def _merge_trees(base, dest, source):
        # CityObject IDs sharing a feature blob must be selected together. A move
        # between features also links the old and new groups through the moved ID.
        features = nx.Graph()
        for tree in (base, dest, source):
            first_id = {}
            features.add_nodes_from(tree)
            for object_id, blob_id in tree.items():
                sibling = first_id.setdefault(blob_id, object_id)
                if sibling != object_id:
                    features.add_edge(sibling, object_id)

        merged = {}
        conflicts = {}
        for group in nx.connected_components(features):
            ids = tuple(sorted(group))
            base_entries, dest_entries, source_entries = (
                {key: tree[key] for key in ids if key in tree} for tree in (base, dest, source)
            )
            if dest_entries == source_entries or source_entries == base_entries:
                merged.update(dest_entries)
            elif dest_entries == base_entries:
                merged.update(source_entries)
            else:
                conflicts[ids] = (base_entries, dest_entries, source_entries)
        return merged, conflicts

    def _resolve_conflicts(self, merged, conflicts, tips):
        conflict_by_id = {key: group for group in conflicts for key in group}
        chosen = {}
        for resolution in self._resolutions:
            object_id, _, choice = resolution.rpartition("=")
            if not object_id or choice not in {"source", "destination", "delete"}:
                raise ValueError(f"Invalid resolution '{resolution}'. Use ID=source, "
                                 "ID=destination, or ID=delete.")
            group = conflict_by_id.get(object_id)
            if group is None:
                raise ValueError(f"CityObject '{object_id}' has no conflict to resolve.")
            if chosen.setdefault(group, choice) != choice:
                raise ValueError(f"Conflicting choices for the feature containing '{object_id}'.")

        for group, choice in chosen.items():
            _, dest, source = conflicts[group]
            if choice == "source":
                merged.update(source)
            elif choice == "destination":
                merged.update(dest)

        remaining = conflicts.keys() - chosen.keys()
        if remaining:
            lines = ["Merge conflicts:"]
            for group in sorted(remaining):
                if len(group) > 1:
                    lines.append("  Linked CityObjects (resolve together):")
                base, dest, source = conflicts[group]
                for key in group:
                    lines.append(
                        f"  {key}: base={base.get(key, '(missing)')} "
                        f"destination={dest.get(key, '(missing)')} "
                        f"source={source.get(key, '(missing)')}"
                    )
            lines.append(f"Retry with --expect {tips} and one --resolve ID=CHOICE per "
                         "conflicting feature. Choose source, destination, or delete.")
            raise ValueError("\n".join(lines))

    def execute(self):
        dest_path = store.branch_path(self._repo, self._dest_branch)
        dest_id = store.get_commit_hash(dest_path)
        if dest_id is None:
            raise ValueError(f"Destination branch '{self._dest_branch}' has no commits "
                             "or does not exist.")

        branches = {dest_path: dest_id}
        if store.is_commit_id(self._source):
            source_id = self._source
        else:
            source_name = self._source.removeprefix("refs/heads/")
            source_path = store.branch_path(self._repo, source_name)
            source_id = dest_id if source_path == dest_path else store.get_commit_hash(source_path)
            if source_id is None:
                raise ValueError(f"Source branch '{source_name}' has no commits or does not exist.")
            branches[source_path] = source_id

        tips = f"{source_id}:{dest_id}"
        if self._resolutions and self._expected_tips is None:
            raise ValueError("Conflict resolutions require --expect from the conflict report.")
        if self._expected_tips is not None and self._expected_tips != tips:
            raise ValueError("The merge tips differ from --expect. Rerun the merge to review "
                             "the current tips before resolving conflicts.")

        objects = self._repo / "objects"
        dag, commits = graph.read_history(objects, (source_id, dest_id))
        if source_id == dest_id or nx.has_path(dag, dest_id, source_id):
            self._resolve_conflicts({}, {}, tips)
            click.echo("Already up to date.")
            return dest_id

        if nx.has_path(dag, source_id, dest_id):
            self._resolve_conflicts({}, {}, tips)
            with store.checked_branches(branches):
                store.replace_branch(dest_path, source_id)
            click.echo(f"Fast-forwarded '{self._dest_branch}' to {source_id}.")
            return source_id

        base_id = self._merge_base(dag, source_id, dest_id)
        base, dest, source = (store.read_tree(objects, commits[commit_id]["objects"])
                              for commit_id in (base_id, dest_id, source_id))
        merged, conflicts = self._merge_trees(base, dest, source)
        self._resolve_conflicts(merged, conflicts, tips)

        author = self._author if self._author is not None else click.prompt("Provide your name")
        with store.checked_branches(branches):
            tree_id = store.write_object(objects, dict(sorted(merged.items())))
            commit_id = store.write_object(objects, {
                "objects": tree_id,
                "parents": [dest_id, source_id],
                "author": author,
                "date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                "message": f"Merge {self._source} into {self._dest_branch}",
            })
            store.replace_branch(dest_path, commit_id)
        click.echo(f"Merged into '{self._dest_branch}' with commit {commit_id}.")
        return commit_id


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
        click.echo(f"Changes from {color}{source_id}{reset} to {color}{dest_id}{reset}")
        if result.added or result.removed or result.changed:
            result.print()
        else:
            click.echo("No changes.")
        return result
