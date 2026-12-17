import numpy as np

def world_vertices(feature, metadata):
    """Returns vertices in world coordinate system"""
    transform = metadata.get("transform", {})
    scale = np.asarray(transform.get("scale", [1, 1, 1]), dtype=float)
    translate = np.asarray(transform.get("translate", [0, 0, 0]), dtype=float)

    vertices = np.asarray(feature["vertices"], dtype=float)
    return vertices * scale + translate

