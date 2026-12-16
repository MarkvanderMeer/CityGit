"""Module that contains logic to handle versioned CityJSON files"""

import abc
import datetime
import hashlib
import json
import jsonpatch
from typing import Dict, List
from scipy.spatial import cKDTree
from colorama import Fore, Style

from cityjson.citymodel import CityJSON, CityObject
from cityjson.storage import CommitObject

import helper_functions.utils as util

class Hashable(abc.ABC):
    """Abstract class that represents a hashable object."""

    @property
    @abc.abstractmethod
    def data(self):
        """Returns the original json data of the object."""

    def hash(self):
        """Computes the hash of the objects."""
        encoded = json.dumps(self.data).encode('utf-8')
        m = hashlib.new('sha1')
        m.update(encoded)

        return m.hexdigest()

class Version(Hashable):
    """Class that represent a version."""

    def __init__(self,
                 data: dict = None, # author, date, message, parent
                 version_name: str = None):
        self._date_format = "%Y-%m-%dT%H:%M:%S.%fZ"
        if data is None:
            self._json = {
                "objects": {}
            }.copy()
        elif isinstance(data["objects"], list):
            raise Exception("This is an old versioning file!")
        else:
            self._json = data

        if version_name is None:
            self._version_name = self.hash()
        else:
            self._version_name = version_name
        self._citymodel = CityJSON()

    @property
    def name(self):
        """Returns the id of this version."""
        return self._version_name

    @name.setter
    def name(self, value):
        """Updates the id of this version."""
        self._version_name = value

    @property
    def parent(self):
        """Returns the parent of this version"""
        return self._json["parents"]

    @property
    def author(self):
        """Returns the author of this version."""
        return self._json["author"]

    @author.setter
    def author(self, value: str):
        """Updates the author of this version."""
        self._json["author"] = value

    @property
    def message(self):
        """Returns the message of this version."""
        return self._json["message"]

    @message.setter
    def message(self, value: str):
        """Updates the value of message."""
        self._json["message"] = value

    @property
    def date(self):
        """Returns the date and time of this version."""
        return datetime.datetime.strptime(self._json["date"], self._date_format)

    @date.setter
    def date(self, value: datetime.datetime):
        """Updates the date and time of this version."""
        self._json["date"] = value.strftime(self._date_format)

    def add_parent(self, value: 'CommitObject'):
        """Adds a parent version to this version."""
        if "parents" not in self._json:
            self._json["parents"] = [value.name]
        else:
            self._json["parents"].append(value.name)

    @property
    def versioned_objects(self) -> List['VersionedCityObject']:
        """Returns a list of versioned city objects."""

        result = []
        for obj_id, vobj_id in self._json["objects"].items():
            if vobj_id not in self._json["objects"].values():
                print("  Object '%s' not found! Skipping..." % vobj_id)
                continue

            obj = CityObject(self._citymodel.cityobjects[vobj_id].data, obj_id)
            vobj = VersionedCityObject(obj, vobj_id)
            result.append(vobj)

        return result

    @property
    def remap_versioned_objects(self) -> Dict[str: 'VersionedCityObject']:
        """Remapping the children names to parent hashes"""
        self._json["objects"] = {
            key: self._json["objects"].get(value, value)
            for key, value in self._json["objects"].items()
        }

    @property
    def versioned_objects_mapping(self) -> Dict[str: 'VersionedCityObject']:
        """Mapping of CityObject id's to versioned city object hashes, only buildings, not building parts."""
        return self._json["objects"]

    def add_cityobject(self, value: 'VersionedCityObject'):
        """Adds the provided versioned city object to the version."""

        if value.has_parents:
            self._json["objects"][value.original_cityobject.name] = value.parent
        else: 
            self._json["objects"][value.original_cityobject.name] = value.name

        self._citymodel.cityobjects[value.name] = value.original_cityobject

    def has_parents(self):
        """Returns 'True' if the version has parents, otherwise 'False'."""
        return "parents" in self._json

    #@property
        #def parents(self) -> List['Version']:
        #    """Returns the id of the parent(s) version(s)."""
        #    if self.has_parents():
        #        return [self._versioning.versions[v]
        #                for v in self._json["parents"]]
        #
        #    return []
    
    # @property
    #def branches(self):
    #    """Returns the list of branch names that link to this version."""
    #    result = [branch_name
    #              for branch_name, version in self._versioning.branches.items()
    #              if version.name == self._version_name]
    #
    #    return result

    #@property
    #def tags(self):
    #    """Returns the list of tag names that link to this version."""
    #    result = [tag_name
    #              for tag_name, version in self._versioning.tags.items()
    #              if version.name == self._version_name]
    #
    #    return result

    @property
    def data(self):
        """Returns the original json data."""
        return self._json

    def __repr__(self):
        repr_dict = self._json.copy()
        del repr_dict["objects"]
        return str(repr_dict)

class VersionedCityObject(Hashable):
    """Class that represents a versioned city object."""

    def __init__(self, cityobject: 'CityObject', name: str = None):
        self._cityobject = cityobject
        if name is None:
            self._name = self.hash()
        else:
            self._name = name

    def __eq__(self, obj):
        return self.__hash__() == obj.__hash__()

    def __hash__(self):
        content = {'coid': self.original_cityobject.name ,'hash': self.hash()}
        encoded = json.dumps(content).encode('utf-8')
        m = hashlib.new('sha1')
        m.update(encoded)

        h = m.hexdigest()
        return int(h, 16)

    @property
    def original_cityobject(self) -> 'CityObject':
        """Returns the original city object."""
        return self._cityobject

    @property
    def parent(self):
        return self._cityobject.data["parents"][0]

    @property
    def children(self):
        return self._cityobject.data["children"]

    @property
    def has_parents(self):
        """Returns 'True' if the CityObject has parents, otherwise 'False'."""
        return "parents" in self._cityobject.data

    @property
    def data(self):
        return self._cityobject.data

    @property
    def name(self):
        """Returns the name of the city object."""
        return self._name

class ChangeDetection:
    """Class that implements the change detection algorithm"""

    def __init__(self, source, dest, source_map, dest_map, header, objects):
        self._source = source #old 
        self._dest = dest #new
        self._source_map = source_map
        self._dest_map = dest_map
        self._header = header
        self._objects = objects

    def geometry_changes(self):

        source = self._source #old
        dest = self._dest #new
        source_map = self._source_map
        dest_map = self._dest_map
        header = self._header

        result = VersionsDiffResult()
        
        # Added keys
        new_keys = dest.keys() - source.keys()
        for new_key in new_keys:
            result.added[new_key] = dest_map[new_key]

        # Removed keys
        removed_keys = source.keys() - dest.keys()
        for removed_key in removed_keys:
            result.removed[removed_key] = source_map[removed_key]

        properties = {}

        # Keys present in both dictionaries
        common_keys = source.keys() & dest.keys()

        for common_key in common_keys:
            meta = source[common_key]["properties_hash"] #String
            if meta not in properties:
                #TODO Depuclication!
                sub_dir, file = util.dir_naming(meta)         
                file_path = self._objects / sub_dir / file
                property = util.read_data(file_path)
                property = property.decode("utf-8")
                property = json.loads(property)
                properties[meta] = property

            # world coordinates source
            vertices_source = util.world_vertices(source[common_key], header)
            vertices_dest = util.world_vertices(dest[common_key], properties[meta])

            # For each vertex in A, find the nearest vertex in B, and vice versa.
            distances_a_to_b, _ = cKDTree(vertices_dest).query(vertices_source)
            distances_b_to_a, _ = cKDTree(vertices_source).query(vertices_dest)
    
            dist = max(distances_a_to_b.max(), distances_b_to_a.max())

            # Value might change later
            if dist > 5:
                result.changed[common_key] = {
                    "source": source_map[common_key],
                    "dest": dest_map[common_key]
                }
            else:
                result.unchanged[common_key] = source_map[common_key]

        return result

    def attribute_change(self):

        source = self._source_citymodel
        dest = self._dest_citymodel

        patch = jsonpatch.make_patch(source, dest)
        return patch


class SimpleVersionDiff:
    """Class that implements the calculation of a diff of two versions."""

    def __init__(self, source_mapping, dest_version: 'Version'):
        self._source_version = source_mapping
        self._dest_version = dest_version
        self._result = VersionsDiffResult()

    def compute(self) -> 'VersionsDiffResult':
        """Computes the diff of the provided versions."""

        new_objects = (set(self._dest_version.versioned_objects) -
                       set(self._source_version.versioned_objects))

        old_objects = (set(self._source_version.versioned_objects) -
                       set(self._dest_version.versioned_objects))

        same_objects = (set(self._dest_version.versioned_objects).intersection(
                        set(self._source_version.versioned_objects)))

        new_names = {obj.original_cityobject.name: obj
                     for obj in new_objects}
        old_names = {obj.original_cityobject.name: obj
                     for obj in old_objects}

        # new_objects might contain changed ones
        common_names = set(obj.original_cityobject.name for obj in new_objects
                           if obj.original_cityobject.name in old_names)

        new_objects = set(obj for obj in new_objects
                          if obj.original_cityobject.name not in common_names)
        old_objects = set(obj for obj in old_objects
                          if obj.original_cityobject.name not in common_names)

        result = VersionsDiffResult()

        for obj_id in common_names:
            result.changed[obj_id] = {
                "source": old_names[obj_id],
                "dest": new_names[obj_id]
            }

        for obj in new_objects:
            result.added[obj.original_cityobject.name] = obj

        for obj in old_objects:
            result.removed[obj.original_cityobject.name] = obj

        for obj in same_objects:
            result.unchanged[obj.original_cityobject.name] = obj
        
        return result

    def hardcode_compute(self) -> 'VersionsDiffResult':
        """Returns a hardcoded diff for testing purposes."""

        result = VersionsDiffResult()

        result.added["NL.IMBAG.Pand.0756100000005855"] = "3805f342e606dc0d480c26e566c4abdb9834e088"
        result.added["NL.IMBAG.Pand.0756100000004231"] = "44bd298855c7ab91c7100dfa1be479979a7545d3"

        #result.removed["building_3"] = "old_hash_3"

        #result.unchanged["building_4"] = "existing_hash_4"

        return result

class VersionsDiffResult:
    """Class that represents a versions' diff result."""

    def __init__(self):
        self.changed: Dict[str, Dict[str, VersionedCityObject]] = {}
        self.added: Dict[str, VersionedCityObject] = {}
        self.removed: Dict[str, VersionedCityObject] = {}
        self.unchanged: Dict[str, VersionedCityObject] = {}

    def print(self):
        """Prints the diff to the output console."""
        print("\nChanges:\n")

        if len(self.changed) > 0:
            print("{color}".format(color=Fore.BLUE), end='')
            for obj_name, objs in self.changed.items():
                old_hash = trim_string(objs["source"])
                new_hash = trim_string(objs["dest"])
                print(f"\tchanged: {obj_name} ({old_hash} -> {new_hash})")

        if len(self.added) > 0:
            print("{color}".format(color=Fore.GREEN), end='')
            for obj_name, obj in self.added.items():
                print("\tadded: {id} ({hash})"
                      .format(id=obj_name, hash=trim_string(obj)))
        if len(self.removed) > 0:
            print("{color}".format(color=Fore.RED), end='')
            for obj_name, obj in self.removed.items():
                print("\tremoved: {id} ({hash})"
                      .format(id=obj_name, hash=trim_string(obj)))

        if len(self.unchanged) > 0:
            print("{color}".format(color=Fore.YELLOW), end='')
            for obj_name, obj in self.unchanged.items():
                print("\tunchanged: {id} ({hash})"
                        .format(id=obj_name, hash=trim_string(obj)))

def trim_string(text, width=15, suffix=".."):
    """Trims a string at the given width."""
    if len(text) > width:
        return f"{text[:width]}{suffix}"

    return text
