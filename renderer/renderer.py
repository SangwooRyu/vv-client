

import numpy as np
import open3d as o3d
import multiprocessing as mp

from draco import decode_draco_mp

class Renderer:
    def __init__(self, config=None, result_writer=None):
        self.config = config
        self.result_writer = result_writer

        self.renderer = None
        self.cam_extrinsic = np.identity(4)
        self.init_renderer()

        self.decoding_manager = mp.Manager()
        self.decoding_q = self.decoding_manager.Queue()
        self.decoding_pool = mp.Pool(processes=4)
    
        self.created_shms = []
        self.managed_shms = {}

    def __del__(self):
        self.decoding_manager.shutdown()
        self.renderer.stop()

    # Add to decoding queue
    def decode(self, data, data_size):
        shm = mp.shared_memory.SharedMemory(create=True, size=data_size)
        shm_out = mp.shared_memory.SharedMemory(create=True, size=self.config.MAX_FRAME_SIZE)

        shm.buf[:data_size] = data['data'][:data_size]
        self.managed_shms[shm.name] = {
            'shm': shm,
        }
        self.managed_shms[shm_out.name] = {
            'shm': shm_out,
            'frame_nr': data['frame_nr'] if 'frame_nr' in data.keys() else None,
            'frame_idx': data['frame_idx'] if 'frame_idx' in data.keys() else None,
            'req_start_ts': data['req_start_ts'] if 'req_start_ts' in data.keys() else None,
            'current_bw': data['current_bw'] if 'current_bw' in data.keys() else None,
            'quality': data['quality'] if 'quality' in data.keys() else None
        }

        res = self.decoding_pool.apply_async(decode_draco_mp, args=(shm.name, shm_out.name, self.decoding_q,))

    # Get from decoding queue and render
    def render(self):
        if not self.decoding_q.empty():
            pcd_info = self.decoding_q.get()
            shm_from_worker = None
            try:
                shm_from_worker = mp.shared_memory.SharedMemory(name=pcd_info['name'])
                pcd_array = np.frombuffer(shm_from_worker.buf, dtype=pcd_info['dtype'])[:pcd_info['arrlen']]
                pcd_array_nd = pcd_array.reshape(pcd_info['shape'])
                pcd = o3d.geometry.PointCloud()
                pcd.points = o3d.utility.Vector3dVector(np.ascontiguousarray(pcd_array_nd[:, :3]))
                pcd.colors = o3d.utility.Vector3dVector(np.ascontiguousarray(pcd_array_nd[:, 3:]))
                self.update_scene([pcd])

                del pcd_array, pcd_array_nd
            finally:
                if shm_from_worker:
                    shm_clean_1 = self.managed_shms.pop(pcd_info['name'])
                    self.result_writer.write_record(shm_clean_1)

                    shm_clean_1['shm'].close()
                    shm_clean_1['shm'].unlink()

                    shm_clean_2 = self.managed_shms.pop(pcd_info['name_in'])
                    shm_clean_2['shm'].close()
                    shm_clean_2['shm'].unlink()

    def init_renderer(self, width=1280, height=720):
        print('[Client] Initializing Renderer..')
        # o3d.utility.set_verbosity_level(o3d.utility.VerbosityLevel.Debug)
        self.renderer = o3d.visualization.Visualizer()
        self.renderer.create_window(width=width, height=height)

        pcd_dummy = o3d.geometry.PointCloud()
        ex_dummy = np.array([[1.0, 0.0, 0.0, -255],
                            [0.0, 0.0, -1.0, 255],
                            [0.0, 1.0, 0.0, 400],
                            [0.0, 0.0, 0.0, 1.0]])
        self.update_scene([pcd_dummy], view=ex_dummy)

    def update_scene(self, pcds, view=None):
        self.renderer.clear_geometries()

        for pcd in pcds:
            self.renderer.add_geometry(pcd)

        self.set_view(view)
        self.renderer.poll_events()
        self.renderer.update_renderer()

    def set_view(self, extrinsic):
        cur_ctr = self.renderer.get_view_control()
        cam_params = cur_ctr.convert_to_pinhole_camera_parameters()
        if extrinsic is not None:
            cam_params.extrinsic = extrinsic
            self.cam_extrinsic = extrinsic
        else:
            cam_params.extrinsic = self.cam_extrinsic
        cur_ctr.convert_from_pinhole_camera_parameters(cam_params)

    def stop(self):
        self.renderer.destroy_window()