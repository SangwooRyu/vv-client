
import time
import aiohttp
import asyncio

from collections import deque

from dash_core.abr_controller import ABRController
from dash_core.bandwidth_meter import BandwidthMeter

class DashModule:
    def __init__(self, config):
        self.config = config

        self.representations = []
        self.bandwidth_meter = None
        self.abr_controller = None
        self.total_num_frames = 0
        self.loop = True

        self.session = None
        self.download_task = None
        self.download_buf = deque()
        self.is_running = False # Download_task is running or not

        self.last_downloaded_frame_nr = -1
        self.target_fps = self.config.MAX_FPS
        self.max_buf_size = self.config.MAX_FPS * self.config.TARGET_BUFFER_SECOND
        
    def set_content_info(self, representations, total_num_frames, target_fps):
        self.representations = representations
        self.abr_controller = ABRController(self.representations)
        self.total_num_frames = total_num_frames
        self.target_fps = target_fps
        self.max_buf_size = target_fps * self.config.TARGET_BUFFER_SECOND

    async def start_dash(self, start_idx=0):
        # Run download thread
        if not self.is_running:
            self.bandwidth_meter = BandwidthMeter()
            self.download_task = asyncio.create_task(self.download_worker(start_idx=start_idx))
        else:
            print('[Client] DASH download task already running!')
        
    async def stop_dash(self):
        if self.is_running and self.download_task:
            print('[Client] Trying to stop DASH download task..')
            self.is_running = False
            self.download_task.cancel()

            try:
                await self.download_task
            except asyncio.CancelledError:
                pass

            print('[Client] DASH download task completed!')
        else:
            print('[Client] No DASH download task running!')

    def get_next_frame(self):
        # print(self.download_buf)
        if self.download_buf:
            data = self.download_buf.popleft()
            return data, len(data['data'])
        return None, 0
    
    def get_next_frame_nr(self):
        if self.download_buf:
            return self.download_buf[0]['frame_nr']
        return -1
    
    def get_last_downloaded_frame_nr(self):
        return self.last_downloaded_frame_nr
    
    def get_current_bps(self):
        current_bandwidth = self.bandwidth_meter.get_bandwidth_bps()
        return current_bandwidth
    
    def get_buffer_size(self):
        if self.download_buf:
            return len(self.download_buf)
        else:
            return 0
    
    def clear_buffer(self):
        if self.download_buf:
            self.download_buf.clear()
    
    async def download_worker(self, start_idx=0):
        print('[Client] DASH download worker started!')
        self.is_running = True

        sever_addr = f'{self.config.WEB_PROTOCOL}://{self.config.SERVER_IP}:{self.config.DASH_PORT}'
        wait_time = 1 / self.target_fps

        selected_rep = self.abr_controller.select_representation_by_level(0)
        cc_time = time.time()
        cc_unit = 1

        cur_idx = start_idx % self.total_num_frames
        frame_counter = start_idx
        async with aiohttp.ClientSession() as session:
            try:
                while self.is_running and cur_idx < self.total_num_frames:
                    if len(self.download_buf) < self.max_buf_size:
                        f_start_ts = time.time()
                        current_bandwidth = self.bandwidth_meter.get_bandwidth_bps()
                        if f_start_ts - cc_time > cc_unit:
                            selected_rep = self.abr_controller.select_representation(current_bandwidth)
                            cc_time = f_start_ts
                        frame_url = selected_rep.template_url.replace('$frame%04d$', f"frame{cur_idx:04d}")
                        full_url = f"{sever_addr}/{frame_url}"

                        download_start = time.time()
                        async with session.get(full_url) as response:
                            response.raise_for_status()
                            data = await response.read()
                        
                        download_end = time.time()
                        download_time = download_end - download_start
                        frame_bps = (len(data) * 8) / download_time
                        self.bandwidth_meter.update(frame_bps)
                        
                        self.last_downloaded_frame_nr = frame_counter
                        data_pack = {
                            'req_start_ts': f_start_ts, 
                            'req_end_ts': download_end,
                            'frame_nr': frame_counter,
                            'frame_idx': cur_idx,
                            'estimated_bw': current_bandwidth,
                            'frame_len': len(data),
                            'frame_bps': frame_bps,
                            'quality': selected_rep.id,
                            'protocol':'dash',
                            'data': data
                        }
                        self.download_buf.append(data_pack)
                        cur_idx += 1
                        if self.loop:
                            cur_idx = cur_idx % self.total_num_frames

                        frame_counter += 1
                    else:
                        await asyncio.sleep(wait_time)
            except asyncio.CancelledError:
                print('[Client] Download worker stop requested!')
            finally:
                self.is_running = False
                print('[Client] DASH download task stopped!')
