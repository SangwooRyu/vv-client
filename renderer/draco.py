
import time
import numpy as np
import open3d as o3d
import DracoPy

from multiprocessing import shared_memory

# Given Open3d point clud, Encode with draco and return binary
def encode_draco(pcd):
    points = np.asarray(pcd.points)
    colors = np.asarray(pcd.colors)

    if colors.dtype == np.float64 or colors.dtype == np.float32:
        colors = (colors * 255.).astype(np.uint8)

    binary = DracoPy.encode(points, colors=colors)

    return binary

# Decode draco encoded file and return numpy points
def decode_draco_as_o3d(fd):
    decoded = DracoPy.decode(fd.read())

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(decoded.points)
    pcd.colors = o3d.utility.Vector3dVector((decoded.colors) / 255.)

    return pcd

def decode_draco_as_np(fd):
    decoded = DracoPy.decode(fd.read())

    points = decoded.points
    colors = decoded.colors / 255.

    return points, colors

# Decode draco encoded file and return numpy points
def decode_draco_bin(bin):
    # try:
    decoded = DracoPy.decode(bin)
    # except Exception as e:
    #     print(e)

    # pcd = o3d.geometry.PointCloud()
    # pcd.points = o3d.utility.Vector3dVector(decoded.points)
    # pcd.colors = o3d.utility.Vector3dVector((decoded.colors) / 255.)

    points = decoded.points
    colors = decoded.colors / 255.

    return points, colors

def decode_draco_from_fs_mp(filepath, shm_name, queue):
    with open(filepath, 'rb') as draco_file:
        points, colors = decode_draco_as_np(draco_file)

    pcd_cat = np.concatenate((points, colors), axis=1)
    
    shm = shared_memory.SharedMemory(name=shm_name)
    shm_array = np.ndarray(pcd_cat.shape, dtype=pcd_cat.dtype, buffer=shm.buf)
    shm_array[:] = pcd_cat[:]

    shm_info = {
        'name': shm.name,
        'shape': pcd_cat.shape,
        'dtype': pcd_cat.dtype,
    }
    queue.put(shm_info)
    shm.close()

def decode_draco_mp(shm_name_in, shm_name_out, queue):
    s = time.time()
    shm = shared_memory.SharedMemory(name=shm_name_in)
    points, colors = decode_draco_bin(bytes(shm.buf))

    pcd_cat = np.concatenate((points, colors), axis=1)
    arr_len = pcd_cat.shape[0] * pcd_cat.shape[1]
    shm_out = shared_memory.SharedMemory(name=shm_name_out)
    shm_out_array = np.frombuffer(shm_out.buf, dtype=pcd_cat.dtype)
    shm_out_array[:arr_len] = pcd_cat.reshape(-1)

    e = time.time()

    shm_info = {
        'name_in': shm.name,
        'name': shm_out.name,
        'shape': pcd_cat.shape,
        'arrlen': arr_len,
        'dtype': pcd_cat.dtype,
        'd_st': s,
        'd_et': e
    }

    queue.put(shm_info)

    del pcd_cat, shm_out_array
    shm.close()
    shm_out.close()