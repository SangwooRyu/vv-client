
import os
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
def decode_draco_bin(bin):
    # try:
    decoded = DracoPy.decode(bin)
    # except Exception as e:
    #     print(e)

    points = decoded.points
    colors = decoded.colors / 255.

    return points, colors

def decode_draco_mp(
    in_shm_name,
    out_shm_name,
    metadata,
    in_buffer_pool_q,
    decoding_q
):
    shm_in = None
    shm_out = None

    compressed_data_view = None
    shm_out_array = None
    pcd_cat = None
    
    s = time.time()

    try:
        shm_in = shared_memory.SharedMemory(name=in_shm_name)
        shm_out = shared_memory.SharedMemory(name=out_shm_name)

        compressed_data_view = memoryview(shm_in.buf)[:metadata['frame_len']]
        points, colors = decode_draco_bin(bytes(compressed_data_view))

        pcd_cat = np.concatenate((points, colors), axis=1)
        arr_len = pcd_cat.shape[0] * pcd_cat.shape[1]

        shm_out_array = np.frombuffer(shm_out.buf, dtype=pcd_cat.dtype)
        required_bytes = arr_len * pcd_cat.dtype.itemsize
        if shm_out_array.nbytes < required_bytes:
            raise Exception(f"[Client] Decoded data size ({required_bytes}B) > out buffer ({shm_out_array.nbytes}B)")
        shm_out_array[:arr_len] = pcd_cat.reshape(-1)

        e = time.time()
        result_info = metadata.copy() 
        result_info.update({
            'out_shm': shm_out.name,
            'shape': pcd_cat.shape,
            'arrlen': arr_len,
            'dtype': pcd_cat.dtype.name,
            'decode_start_ts': s,
            'decode_end_ts': e,
            'error': None
        })

        decoding_q.put(result_info)
    except Exception as e:
        print(f"[Client] decode_draco_mp failed: {e}")
        error_info = metadata.copy() if metadata else {}
        error_info.update({
            'error': str(e),
            'out_shm': out_shm_name,
        })
        decoding_q.put(error_info)

    finally:
        if compressed_data_view is not None:
            del compressed_data_view
        
        if shm_out_array is not None:
            del shm_out_array

        if pcd_cat is not None:
            del pcd_cat

        if shm_in:
            shm_in.close()
            in_buffer_pool_q.put(in_shm_name)

        if shm_out:
            shm_out.close()