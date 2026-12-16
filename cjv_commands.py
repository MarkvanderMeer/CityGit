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
#from helper_functions.graph import GraphHistoryLog, History, SimpleHistoryLog
#from cityjson.versioning import VersionedCityJSON, SimpleVersionDiff, VersionedCityObject

from cjio import cityjson
from deepdiff import DeepDiff, Delta

init()

class LogCommand:
    """Class that implements the log command."""

    def __init__(self, repository, refs, graph=False):
        self._repo = repository
        self._refs = refs
        self._graph = graph

    def set_refs(self, refs):
        """Set the refs to be used as end-points of the output graph."""
        self._refs = refs

    def execute(self):
        """Executes the log command, printing the graph of history."""

        version_count = len(self._repository.versioning.versions)
        if version_count > 0:
            print("Found {}{}{} versions.\n".format(Fore.GREEN,
                                                    version_count,
                                                    Style.RESET_ALL))
        else:
            print("No versions found. Doei!")
            return

        history = History(self._citymodel)
        for ref in self._refs:
            history.add_versions(self._citymodel.versioning.resolve_ref(ref))

        if self._graph:
            logger = GraphHistoryLog(history)
        else:
            logger = SimpleHistoryLog(history)

        logger.print_all()

class DiffCommand:
    """Class that implements the diff command."""

    def __init__(self, citymodel: 'VersionedCityJSON', new_version, old_version):
        self._citymodel = citymodel
        self._new_version = new_version
        self._old_version = old_version

    def execute(self):
        """Executes the diff command."""
        cm = self._citymodel

        new_version = cm.versioning.get_version(self._new_version)
        old_version = cm.versioning.get_version(self._old_version)

        diff = SimpleVersionDiff(old_version, new_version)
        result = diff.compute()

        print("This is the diff between {commit_color}{new_version}"
              "{reset_style} and {commit_color}{old_version}{reset_style}"
              .format(new_version=new_version.name,
                      old_version=old_version.name,
                      commit_color=Fore.YELLOW,
                      reset_style=Style.RESET_ALL))

        result.print()

class RehashCommand:
    """Class that implements the rehash command."""

    def __init__(self, citymodel: 'VersionedCityJSON', output_file):
        self._citymodel = citymodel
        self._output = output_file

    def execute(self):
        """Executes the rehash command."""
        cm = self._citymodel

        # To keep the mapping between old and new keys
        keypairs = {}
        ver_keypairs = {}

        print ("City Objects:")

        # Re-hash the city objects
        new_cityobjects = {}
        for obj_key, obj in cm.cityobjects.items():
            #TODO Later we'll have to do that first for the second-layer objects
            # and then for first ones
            new_key = util.get_hash_of_object(obj)
            print("{newkey} <- {oldkey}".format(newkey=new_key, oldkey=obj_key))
            keypairs[obj_key] = new_key

            new_cityobjects[new_key] = cm.cityobjects[obj_key]

        print("Versions:")

        history = History(cm)
        for branch, version in cm.versioning.branches.items():
            history.add_versions(version.name)

        dag = history.dag

        new_versions = {}
        sorted_keys = list(nx.topological_sort(dag))
        for ver_key in sorted_keys:
            version = cm.versioning.versions[ver_key]
            new_objects = []
            for obj_key in version.versioned_objects:
                new_objects.append(keypairs[obj_key])
            version.data["objects"] = new_objects

            if version.has_parents:
                new_parents = []
                for parent in version.parents:
                    new_parents.append(ver_keypairs[parent.name])
                version.data["parents"] = new_parents

            new_key = util.get_hash_of_object(version.data)
            print("{newkey} <- {oldkey}".format(newkey=new_key, oldkey=ver_key))

            new_versions[new_key] = version.data
            ver_keypairs[ver_key] = new_key

        new_branches = {}
        for branch, version in cm.versioning.branches.items():
            new_branches[branch] = ver_keypairs[version.name]

        new_tags = {}
        for tag, version in cm.versioning.tags.items():
            new_tags[tag] = ver_keypairs[version.name]

        cm.cityobjects = new_cityobjects
        cm.data["versioning"]["versions"] = new_versions
        cm.data["versioning"]["branches"] = new_branches
        cm.data["versioning"]["tags"] = new_tags

        print("Saving as {0}...".format(self._output))
        with open(self._output, "w") as outfile:
            json.dump(cm.data, outfile)

class CommitCommand:
    """Class that implements the commit command."""

    # TODO: Check usage of each variable and see if its possible to remove / merge lines or variables

    def __init__(self, parent_commit, new_citymodel,objects, author, message):
        self._commit = parent_commit
        self._new_citymodel = new_citymodel
        self._path = objects
        self._author = author
        self._message = message

    def execute(self):

        parent_commit = self._commit
        new_citymodel = self._new_citymodel

        new_version = cjv.Version()

        retrieval = RetrieveCommand(self._path)
        parent_commit = retrieval.commit(parent_commit)
        old_citymodel = []
        
        if parent_commit is not None:
            for blob_name in parent_commit.data["objects"].values():
                print("blob_name", blob_name)
                blob = retrieval.blob_cd(blob_name)
                old_citymodel.append(blob)

        if len(parent_commit.name) != 0: 
            parent_mapping = parent_commit.data
            # Give version a parent
            new_version.add_parent(parent_commit)
        else:
            parent_mapping = {}

        # Set new version info
        new_version.author = self._author
        new_version.date = datetime.datetime.now()
        new_version.message = self._message

        # Add all objects to new version
        for obj_id, obj in new_citymodel.cityobjects.items():
            new_object = cjv.VersionedCityObject(cjm.CityObject(obj, obj_id))
            new_version.add_cityobject(new_object)

        new_version.remap_versioned_objects

        test_path = ".cjv/objects/temp.json"

        new_citymodel.save(test_path)

        cjseq = cjs.CityJSONToSequences(
            input_file=test_path, 
            output_file=test_path + "l" 
            )
        cjseq.convert()

        new_features = []

        with open(test_path+"l", "r") as f:
            header = json.loads(next(f))

            new_features = [
                json.loads(line)
                for line in f
                if line.strip()
            ]

        source_map = {obj["id"]: obj for obj in old_citymodel}
        dest_map = {obj["id"]: obj for obj in new_features}

        changes = cjv.ChangeDetection(source_map,
                                      dest_map,
                                      parent_mapping['objects'],
                                      new_version.versioned_objects_mapping,
                                      header,
                                      self._path)

        result = changes.geometry_changes()

        if (len(result.added) == 0 and
                len(result.removed) == 0 and
                len(result.changed) == 0):
            print("Nothing changed! Skipping this...")
            return None, None

        result.print()

        # Deal with branches 
        #if (vers.is_branch(self._ref) or
        #        len(vers.versions) == 1):
        #    print("Updating {branch} to {id}".format(branch=self._ref,
        #                                             id=new_version.name))
        #    vers.set_branch(self._ref, new_version)

        return new_version, result

class BranchCommand:
    """Class that creates a branch at a given ref"""

    def __init__(self, citymodel: 'VersionedCityJSON', ref, branch_name, output_file):
        self._citymodel = citymodel
        self._ref = ref
        self._branch_name = branch_name
        self._output_file = output_file

    def set_ref(self, ref):
        """Set the ref to be used as point for the new branch."""
        self._ref = ref

    def execute(self):
        """Executes the branch command."""
        vcm = self._citymodel

        version = util.find_version_from_ref(self._ref, vcm["versioning"])

        if util.is_ref_branch(self._branch_name, vcm["versioning"]):
            print("Branch '{branch}' already exists! "
                  "Nothing to do.".format(branch=self._branch_name))
            return

        print("Creating '{branch}' at"
              " {version}...".format(branch=self._branch_name, version=version))

        vcm["versioning"]["branches"][self._branch_name] = version

        print("Saving file at {filename}...".format(filename=self._output_file))

        vcm.save(self._output_file)

        print("Done! Tot ziens.")

class BranchDeleteCommand:
    """Class that deletes a branch"""

    def __init__(self, citymodel: 'VersionedCityJSON', branch_name, output_file):
        self._citymodel = citymodel
        self._branch_name = branch_name
        self._output_file = output_file

    def execute(self):
        """Executes the delete branch command."""
        vcm = self._citymodel

        if not util.is_ref_branch(self._branch_name, vcm["versioning"]):
            print("Branch '{branch}' does not exist! "
                  "Nothing to do.".format(branch=self._branch_name))
            return

        del vcm["versioning"]["branches"][self._branch_name]

        print("Saving file at {filename}...".format(filename=self._output_file))

        vcm.save(self._output_file)

        print("Done! Tot ziens.")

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

class StoreCommand:
    """Class that implements storing a CityJSON file to the local storage."""

    def __init__(self, citymodel, changes, objects, version):
        self._citymodel = citymodel
        self._changes = changes
        self._objects = objects 
        self._version = version

    def blob(self):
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

        # Dummy file, otherwise it overwrites my own test datasets.
        test_path = "datasets/buildings/test.json"

        cm.save(test_path)

        #Convert a CityJSON file to a CityJSONSequence file
        cjseq = cjs.CityJSONToSequences(
            input_file = test_path, 
            output_file = test_path + "l"
        )
        cjseq.convert()

        # Make output dir for new features
        output_dir = self._objects

        mapping = self._version.versioned_objects_mapping

        # Splits all CityJSONSequence features into separate files
        with open(test_path + "l", "r", encoding="utf-8") as f:

            empty_hash = "empty"

            first_line = f.readline()

            blob = cjs.BlobObject(data=json.loads(first_line))

            properties_hash, compressed, name, header = blob.split(first_line, empty_hash)

            prefix, file_name = util.dir_naming(properties_hash)
    
            sub_dir = output_dir / prefix
            sub_dir.mkdir(exist_ok=True)

            out_file = sub_dir / f"{name}.jsonl"
            out_file_binary = sub_dir / f"{file_name}"

            if not out_file_binary.exists():
                blob.write(file=out_file, data=header)
                blob.write_binary(file=out_file_binary, data=compressed)
                print(f"Writing {name} to ---> {out_file_binary}")

            # Iterate over hash name and compressions
            for line in f:

                _, compressed, name, feature = blob.split(line, properties_hash)

                if name in cm.cityobjects.keys():
                    #TODO Depuclication!
                    hash_id = mapping[name]

                    prefix, file_name = util.dir_naming(hash_id)

                    sub_dir = output_dir / prefix
                    sub_dir.mkdir(exist_ok=True)

                    out_file = sub_dir / f"{name}.jsonl"
                    out_file_binary = sub_dir / f"{file_name}"

                    # Prevent overwriting
                    if not out_file_binary.exists():
                        blob.write(out_file, feature)
                        blob.write_binary(out_file_binary, compressed)
                        print(f"Writing {name} to ---> {out_file_binary}")

    def tree(self):
        mapping = self._version.versioned_objects_mapping

        tree = cjs.TreeObject(mapping)

        compressed = tree.encode()

        # Make output dir for new features
        output_dir = self._objects

        prefix, file_name = util.dir_naming(tree.name())

        #TODO Depuclication!
        sub_dir = output_dir / prefix
        sub_dir.mkdir(exist_ok=True)

        out_file_binary = sub_dir / f"{file_name}"

        # Prevent overwriting
        if not out_file_binary.exists():
            tree.write_binary(out_file_binary, compressed)
            print(f"Writing tree {tree.name()} to ---> {out_file_binary}")

        return tree.name()

    def commit(self, tree):
        version = self._version

        commit = cjs.CommitObject(version=version.data, tree=tree)

        commit.switch_tree

        compressed = commit.encode()

        output_dir = self._objects

        prefix, file_name = util.dir_naming(commit.name)

        #TODO Depuclication!
        sub_dir = output_dir / prefix
        sub_dir.mkdir(exist_ok=True)

        out_file_binary = sub_dir / f"{file_name}"

        # Prevent overwriting
        if not out_file_binary.exists():
            commit.write_binary(out_file_binary, compressed)
            print(f"Writing commit {commit.name} to ---> {out_file_binary}")

        return commit.name
        
    def execute(self):

        # Store blobs in storage
        self.blob()

        # Store tree in storage
        tree = self.tree()

        # Store commit in storage
        commit_name = self.commit(tree)  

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

    # For the sake of just making somthing:
    # Make new function that retrieves blob objects from storage for change detection
    # IMPORTANT: Can be jsonl -> CityObject and skip the CityJSON totally.
    # But first rewrite the change detection / design the architecture 
    # and then rewrite CommitCommand for it to fully work


    def blob_cd(self,name):
        #TODO Depuclication!
        sub_dir, file = util.dir_naming(name)
                
        file_path = self._objects / sub_dir / file

        blob_object = util.read_data(file_path)
        
        blob_object = blob_object.decode("utf-8")

        blob_object = json.loads(blob_object)

        print(f"Blob object retrieved: {blob_object["id"]}\n")

        return blob_object

    def tree(self, name):
        #TODO Depuclication!
        sub_dir, file = util.dir_naming(name)
        
        file_path = self._objects / sub_dir / file
        
        tree_object = util.read_data(file_path)

        tree_object = tree_object.decode("utf-8")

        print(f"Tree object retrieved: {tree_object}")

        return json.loads(tree_object)

    def commit(self, name):
        if name is not None:
            #TODO Depuclication!
            sub_dir, file = util.dir_naming(name)

            file_path = self._objects / sub_dir / file
            
            commit_object = util.read_data(file_path)

            commit_object = commit_object.decode("utf-8")

            commit_object = json.loads(commit_object)

            tree_id = commit_object['objects']

            objects = self.tree(tree_id)

            commit_object["objects"] = objects

            commit_object = cjs.CommitObject(version=commit_object, tree=tree_id, name=name)

            print(f"Commit object retrieved: {commit_object}")
            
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