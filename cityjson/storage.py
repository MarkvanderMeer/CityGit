"""Module that contains logic to store and retrieve features from storage"""

import abc
import hashlib
import subprocess
import json 
import datetime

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

class CityJSONToSequences:
    """Class that converts a CityJSON file to CityJSON Features"""
    
    def __init__(self, input_file, output_file):
        self._input_file = input_file
        self._output_file = output_file

    def convert(self):
        with open(self._output_file, "w") as f:
            subprocess.run(
                ["cjseq", "cat", str(self._input_file)],
                stdout=f,
                check=True
            )

class SequencesToCityJSON:
    """Class that converts CityJSON Features to a CityJSON file"""

    def __init__(self, input_file, output_file):
            self._input_file = input_file
            self._output_file = output_file
    
    def convert(self):
        with open(self._output_file, "w") as f:
            subprocess.run(
                ["cjseq", "collect", str(self._input_file)],
                stdout=f,
                check=True
            )


class BlobObject(Hashable):
    """Class that represents a Blob object in the storage"""

    def __init__(self, data):
        self._json = data

    @property
    def data(self):
        """Returns the original json data."""
        return self._json

    @data.setter
    def data(self, value):
        """Updates the json data."""
        self._json = value

    @classmethod
    def split(cls, line, properties_hash):
        """Creates the BlobObjects from a CityJSONSequence file."""

        # TODO: what happens with this test?
        if not line.strip():
            raise ValueError(f"Invalid CityJSONSequence: empty line.")

        feature = json.loads(line)

        # TODO: make this clean, remove code where possible.
        if properties_hash == "empty":
            blob = cls(feature)
            name = "properties"
            hashssss = blob.hash()
        else:
            hashssss = properties_hash
            name = feature["id"]
            feature["properties_hash"] = properties_hash
            blob = cls(feature)

        compressed = blob.encode()

        return hashssss, compressed, name, feature

    def encode(self):
        """Encodes and compresses the blob object"""
        encoded = json.dumps(self.data).encode("utf-8")
        compressed = util.compress_header(encoded)
        decompressed = util.simulate_compressiong(compressed)
        assert encoded == decompressed

        return compressed
    
    def write(self, file, data):
        with open(file, "w") as feature_file:
            feature_file.write(json.dumps(data, indent=4))

    def write_binary(self, file, data): 
        with open(file, "wb") as feature_file:
            feature_file.write(data)

class TreeObject(Hashable):

    def __init__(self, mapping, name: str = None):
        self._mapping = mapping
        if name is None:
            self._name = self.hash
        else:
            self._name = name
            
    @property
    def name(self):
        """Returns the name of the tree object"""
        return self._name

    @property
    def cityobjects(self):
        """Returns the names of CityObjects"""
        return self._mapping.values()

    @property
    def versionedobjects(self):
        """Returns the hashes of versionedCityObjects"""
        return self._mapping.keys()

    @property
    def data(self):
        """Returns the original mapping"""
        return self._mapping

    @data.setter
    def data(self, key, value):
        """Updates an entry of the mapping"""
        self._mapping[key] = value

    def encode(self):
        """Encodes and compresses the tree object"""
        encoded = json.dumps(self._mapping).encode("utf-8")
        compressed = util.compress_header(encoded)
        decompressed = util.simulate_compressiong(compressed)
        assert encoded == decompressed

        return compressed
    
    def write(self, file, data):
        with open(file, "w") as file:
            file.write(json.dumps(data, indent=4))
    
    def write_binary(self, file, data): 
        with open(file, "wb") as file:
            file.write(data)

class CommitObject(Hashable):

    def __init__(self, version, tree, name: str = None):
        self._json = version 
        self._tree = tree # tree hash
        if name is None:
            self._name = self.hash()
        else:
            self._name = name

    @property
    def name(self):
        """Returns the name of the commit."""
        return self._name

    @property
    def tree(self):
        return self._tree

    @property
    def parent(self):
        """Returns the parent of the commit"""
        return self._json["parent"]

    @property
    def author(self):
        """Returns the author of the commit."""
        return self._json["author"]
      
    @property
    def message(self):
        """Returns the message of the commit."""
        return self._json["message"]

    @property
    def date(self):
        """Returns the date and time of the commit."""
        return datetime.datetime.strptime(self._json["date"], self._date_format)

    @property
    def switch_tree(self):
        self._json["objects"] = self._tree

    @property
    def data(self):
        return self._json
  
    
    def encode(self):
        """Encodes and compresses the commit object"""
        encoded = json.dumps(self._json).encode("utf-8")
        compressed = util.compress_header(encoded)
        decompressed = util.simulate_compressiong(compressed)
        assert encoded == decompressed

        return compressed
    
    def write(self, file, data):
        with open(file, "w") as file:
            file.write(json.dumps(data, indent=4))
    
    def write_binary(self, file, data): 
        with open(file, "wb") as file:
            file.write(data)

    def __repr__(self):
        repr_dict = self._json.copy()
        #del repr_dict["objects"]
        return str(repr_dict)