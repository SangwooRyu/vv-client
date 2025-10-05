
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

        self.session = None
        self.download_task = None
        self.download_buf = deque()
        self.is_running = False # Download_task is running or not

        self.max_buf_size = self.config.TARGET_FPS * self.config.TARGET_BUFFER_SECOND
        
    def set_content_info(self, representations, total_num_frames):
        self.representations = representations
        self.abr_controller = ABRController(self.representations)
        self.total_num_frames = total_num_frames

    async def start_dash(self, start_idx=0):
        # Run download thread
        if not self.is_running:
            self.bandwidth_meter = BandwidthMeter()
            self.download_task = await asyncio.create_task(self.download_worker(start_idx=start_idx))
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
        if self.download_buf:
            data = self.download_buf.popleft()
            return data, len(data)
        return None, 0
    
    async def download_worker(self, start_idx=0):
        print('[Client] DASH download worker started!')
        self.is_running = True

        sever_addr = f'{self.config.WEB_PROTOCOL}://{self.config.SERVER_IP}:{self.config.DASH_PORT}'
        wait_time = 1 / self.config.TARGET_FPS

        cur_idx = start_idx
        async with aiohttp.ClientSession() as session:
            try:
                while self.is_running and cur_idx < self.total_num_frames:
                    if len(self.download_buf) < self.max_buf_size:
                        current_bandwidth = self.bandwidth_meter.get_bandwidth_bps()
                        selected_rep = self.abr_controller.select_representation(current_bandwidth)
                        frame_url = selected_rep.template_url.replace('$frame%04d$', f"frame{cur_idx:04d}")
                        full_url = f"{sever_addr}/{frame_url}"

                        download_start = time.time()
                        async with session.get(full_url) as response:
                            response.raise_for_status()
                            data = await response.read()
                        
                        download_time = time.time() - download_start
                        self.bandwidth_meter.update(download_time, len(data))
                        
                        self.download_buf.append(data)
                        cur_idx += 1
                    else:
                        await asyncio.sleep(wait_time)
            except asyncio.CancelledError:
                print('[Client] Download worker stop requested!')
            finally:
                self.is_running = False
                print('[Client] DASH download task stopped!')
