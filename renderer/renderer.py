
import time
import numpy as np
import open3d as o3d
import multiprocessing as mp
from multiprocessing.managers import SharedMemoryManager
from functools import partial
import queue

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

        self.smm = SharedMemoryManager()
        self.smm.start() # Start Shared Memory Manager

        self.buffers = {}     # Dict to hold main process's SHM objects
        self.buffer_count = 16

        self.in_buffer_pool = self.decoding_manager.Queue()
        for _ in range(self.buffer_count):
            shm_in = self.smm.SharedMemory(size=self.config.MAX_COMPRESSED_FRAME_SIZE)
            self.buffers[shm_in.name] = shm_in
            self.in_buffer_pool.put(shm_in.name)

        self.out_buffer_pool = self.decoding_manager.Queue()
        for _ in range(self.buffer_count):
            shm_out = self.smm.SharedMemory(size=self.config.MAX_DECODED_FRAME_SIZE)
            self.buffers[shm_out.name] = shm_out
            self.out_buffer_pool.put(shm_out.name)

    def _worker_error_callback(self, in_shm_name, out_shm_name, error):
        self.in_buffer_pool.put(in_shm_name)
        self.out_buffer_pool.put(out_shm_name)

    def __del__(self):
        self.stop()

    # Add to decoding queue
    def decode(self, data, data_size):
        in_shm_name = None
        out_shm_name = None

        try:
            in_shm_name = self.in_buffer_pool.get_nowait()
            out_shm_name = self.out_buffer_pool.get_nowait()
        except queue.Empty:
            if in_shm_name:
                self.in_buffer_pool.put(in_shm_name)
            
            print("[Debug] Buffer pool busy. Skipping decode frame.")
            return

        try:
            shm_in = self.buffers[in_shm_name]
            shm_in.buf[:data_size] = data['data'][:data_size]

            metadata = {k: v for k, v in data.items() if k != 'data'}

            error_callback_with_args = partial(
                self._worker_error_callback, 
                in_shm_name, 
                out_shm_name
            )

            res = self.decoding_pool.apply_async(
                decode_draco_mp, 
                args=(
                    in_shm_name, 
                    out_shm_name,
                    metadata,
                    self.in_buffer_pool,
                    self.decoding_q
                ),
                error_callback=error_callback_with_args
            )
        except Exception as e:
            self.in_buffer_pool.put(in_shm_name)
            self.out_buffer_pool.put(out_shm_name)

    # Get from decoding queue and render
    def render(self):
        render_info = {
            'latency': -1,
            'frame_nr': -1
        }
        if not self.decoding_q.empty():
            pcd_info = self.decoding_q.get()
            shm_from_worker = None
            pcd_array = None
            pcd_array_nd = None

            try:
                if pcd_info.get('error'):
                    print(f"[Render Error] Worker failed: {pcd_info['error']}")
                    return render_info
                shm_from_worker = mp.shared_memory.SharedMemory(name=pcd_info['out_shm'])
                pcd_array = np.frombuffer(shm_from_worker.buf, dtype=pcd_info['dtype'])[:pcd_info['arrlen']]
                pcd_array_nd = pcd_array.reshape(pcd_info['shape'])
                self.pcd_to_render.points = o3d.utility.Vector3dVector(np.ascontiguousarray(pcd_array_nd[:, :3]))
                self.pcd_to_render.colors = o3d.utility.Vector3dVector(np.ascontiguousarray(pcd_array_nd[:, 3:]))
                self.update_scene()
                end_ts = time.time()

                e2e_latency = end_ts - pcd_info['req_start_ts']
                result_record = {k: v for k, v in pcd_info.items() if k != 'out_shm'}
                result_record.update({
                    'end_ts': end_ts,
                    'latency': e2e_latency
                })
                self.result_writer.write_record(result_record)

                render_info['frame_nr'] = pcd_info['frame_nr']
                render_info['latency'] = e2e_latency
                render_info['end_ts'] = end_ts

            except Exception as e:
                print(f"[Render Error] Main render loop error: {e}")
            finally:
                if pcd_array_nd is not None:
                    del pcd_array_nd
                if pcd_array is not None:
                    del pcd_array

                if shm_from_worker:
                    shm_from_worker.close()

                if pcd_info and pcd_info.get('out_shm'):
                    self.out_buffer_pool.put(pcd_info['out_shm'])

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
        if self.decoding_pool:
            self.decoding_pool.close()
            self.decoding_pool.join()
        if self.decoding_manager:
            self.decoding_manager.shutdown()
        if self.smm:
            self.smm.shutdown()
        
        if self.renderer:
            self.renderer.destroy_window()

        self.renderer = None
        self.smm = None
        self.decoding_pool = None
        self.decoding_manager = None