"""Module that contains logic to store features of versioned CityJSON files"""

import abc
import hashlib
import subprocess
import json 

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
            print(feature)
            hashssss = blob.hash()
        else:
            hashssss = properties_hash
            name = feature["id"]
            feature["properties_hash"] = properties_hash
            blob = cls(feature)

        encoded = json.dumps(blob.data).encode("utf-8")

        compressed = util.compress_header(encoded)
        
        decompressed = util.simulate_compressiong(compressed)
        
        assert encoded == decompressed

        return hashssss, compressed, name, feature

    def write(self, file, data):
        with open(file, "w") as feature_file:
            feature_file.write(json.dumps(data, indent=4))

    def write_binary(self, file, data): 
        with open(file, "wb") as feature_file:
            feature_file.write(data)

