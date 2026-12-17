import zlib
import struct
import json

def compress_header(data):
    """ Add header to store length of compressed data"""

    compressed = zlib.compress(data)

    # Pack the length of the compressed data as an unsigned 4-byte integer
    header = struct.pack('I', len(compressed))
    return header + compressed

def validate_decompression(data):
    """ Validate the data length using the header before decompression."""

    # Ensure there are at least 4 bytes for the header
    if len(data) < 4:
        raise ValueError("Can't contain header")

    # Extract the header and determine the expected length
    header = data[:4]
    expected_length = struct.unpack('<I', header)[0]
    actual_length = len(data) - 4

    # Validate that the data is complete
    if actual_length != expected_length:
        raise ValueError(f"Truncated data: expected {expected_length} bytes, got {actual_length}")

    # If valid, decompress the data
    compressed = data[4:]
    return zlib.decompress(compressed)

def simulate_compressing(data):
    # Simulate a truncated stream by removing some bytes from the end
    try:
        decompressed = validate_decompression(data)
        return decompressed
    except Exception as e:
        print("Error during decompression:", e)
        raise

def decompressioning(data):
    try:
        decompressed = validate_decompression(data)
        # Process the decompressed data
    except (ValueError, zlib.error) as e:
        if "Incorrect header check" in str(e):
            # Handle the error
            print("Error: Incorrect header check. The compressed data may be corrupted or in the wrong format.")
        else:
            # Handle other zlib errors
            print("Error:", e)
    return decompressed

def read_data(file_path):
    with open(file_path, "rb") as f:
        data = f.read()
        decompressed = decompressioning(data)
    return decompressed

def dir_naming(name):
    """Returns the name of the sub-directory and the actual file name"""
    sub_dir_name = name[:2]
    file_name = name[2:]

    return sub_dir_name, file_name

def set_dir(output_dir, name):
    prefix, file_name = dir_naming(name)
    
    sub_dir = output_dir / prefix
    sub_dir.mkdir(exist_ok=True)

    return sub_dir / f"{file_name}"

def read_object(dir, name):
    sub_dir, file = dir_naming(name)
                    
    file_path = dir / sub_dir / file

    object = read_data(file_path)
    
    object = object.decode("utf-8")

    return json.loads(object)