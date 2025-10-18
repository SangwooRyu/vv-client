
import time
import numpy as np
import open3d as o3d
import multiprocessing as mp

from draco import decode_draco_mp

class Renderer:
    def __init__(self, config=None, result_writer=None):
        self.config = config
        self.result_writer = result_writer

        self.renderer = None
        self.pcd_to_render = None
        self.init_renderer()

        self.use_view_trace = False
        self.frame_count = 0

        self.decoding_manager = mp.Manager()
        self.decoding_q = self.decoding_manager.Queue()
        self.decoding_pool = mp.Pool(processes=4)

        self.managed_shms = {}

    def __del__(self):
        self.decoding_manager.shutdown()
        # self.renderer.stop()

    # Add to decoding queue
    def decode(self, data, data_size):
        shm = mp.shared_memory.SharedMemory(create=True, size=data_size)
        shm_out = mp.shared_memory.SharedMemory(create=True, size=self.config.MAX_FRAME_SIZE)

        shm.buf[:data_size] = data['data'][:data_size]
        self.managed_shms[shm.name] = {
            'shm': shm,
        }
        shm_obj = data.copy()
        shm_obj['shm'] = shm_out

        self.managed_shms[shm_out.name] = shm_obj
        res = self.decoding_pool.apply_async(decode_draco_mp, args=(shm.name, shm_out.name, self.decoding_q,))

    # Get from decoding queue and render
    def render(self):
        render_info = {
            'latency': -1,
            'frame_nr': -1
        }
        if not self.decoding_q.empty():
            pcd_info = self.decoding_q.get()
            shm_from_worker = None
            try:
                shm_from_worker = mp.shared_memory.SharedMemory(name=pcd_info['name'])
                pcd_array = np.frombuffer(shm_from_worker.buf, dtype=pcd_info['dtype'])[:pcd_info['arrlen']]
                pcd_array_nd = pcd_array.reshape(pcd_info['shape'])
                self.pcd_to_render.points = o3d.utility.Vector3dVector(np.ascontiguousarray(pcd_array_nd[:, :3]))
                self.pcd_to_render.colors = o3d.utility.Vector3dVector(np.ascontiguousarray(pcd_array_nd[:, 3:]))
                self.update_scene()
                end_ts = time.time()

                del pcd_array, pcd_array_nd
            finally:
                if shm_from_worker:
                    shm_clean_1 = self.managed_shms.pop(pcd_info['name'])

                    e2e_latency = end_ts - shm_clean_1['req_start_ts']
                    shm_clean_1['end_ts'] = end_ts
                    shm_clean_1['latency'] = e2e_latency
                    shm_clean_1['decode_start_ts'] = pcd_info['decode_start_ts']
                    shm_clean_1['decode_end_ts'] = pcd_info['decode_end_ts']

                    self.result_writer.write_record(shm_clean_1)
                    
                    render_info['frame_nr'] = shm_clean_1['frame_nr']
                    render_info['latency'] = e2e_latency
                    render_info['end_ts'] = end_ts

                    shm_clean_1['shm'].close()
                    shm_clean_1['shm'].unlink()

                    shm_clean_2 = self.managed_shms.pop(pcd_info['name_in'])
                    shm_clean_2['shm'].close()
                    shm_clean_2['shm'].unlink()

        return render_info

    def init_renderer(self, width=1280, height=720):
        print('[Client] Initializing Renderer..')
        # o3d.utility.set_verbosity_level(o3d.utility.VerbosityLevel.Debug)
        self.renderer = o3d.visualization.Visualizer()
        self.renderer.create_window(width=width, height=height)

        self.pcd_to_render = o3d.geometry.PointCloud()
        view_dummy = np.array([[1.0, 0.0, 0.0, -255],
                            [0.0, 0.0, -1.0, 255],
                            [0.0, 1.0, 0.0, 400],
                            [0.0, 0.0, 0.0, 1.0]])
        
        self.renderer.add_geometry(self.pcd_to_render)
        self.set_view(view_dummy)

        self.renderer.poll_events()
        self.renderer.update_renderer()

    def update_scene(self):
        if self.frame_count % self.config.BBOX_UPDATE_INTERVAL == 0:
            view_control = self.renderer.get_view_control()

            current_params = view_control.convert_to_pinhole_camera_parameters()
            saved_extrinsic = current_params.extrinsic

            self.renderer.clear_geometries()
            self.renderer.add_geometry(self.pcd_to_render)

            new_params = view_control.convert_to_pinhole_camera_parameters()
            new_params.extrinsic = saved_extrinsic
            view_control.convert_from_pinhole_camera_parameters(new_params)
        else:
            self.renderer.update_geometry(self.pcd_to_render)
        
        if self.use_view_trace:
            self.set_view()
        self.renderer.poll_events()
        self.renderer.update_renderer()

        self.frame_count += 1

    def set_view(self, extrinsic):
        # Later modify to set extrinsic from file and frame_count
        cur_ctr = self.renderer.get_view_control()
        cam_params = cur_ctr.convert_to_pinhole_camera_parameters()
        if extrinsic is not None:
            cam_params.extrinsic = extrinsic
            self.cam_extrinsic = extrinsic
        else:
            cam_params.extrinsic = self.cam_extrinsic
        cur_ctr.convert_from_pinhole_camera_parameters(cam_params)
    
    def get_view(self):
        cur_ctr = self.renderer.get_view_control()
        cam_params = cur_ctr.convert_to_pinhole_camera_parameters()
        
        return cam_params.extrinsic

    def stop(self):
        self.renderer.destroy_window()