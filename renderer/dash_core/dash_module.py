
import time
import aiohttp
import asyncio

import io
import struct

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
        self.total_num_segments = 0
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
        self.total_num_segments = len(self.representations[0].segments)
        self.target_fps = target_fps
        self.max_buf_size = target_fps * self.config.TARGET_BUFFER_SECOND

    async def start_dash(self, start_frame_nr=0):
        # Run download thread
        if not self.is_running:
            self.bandwidth_meter = BandwidthMeter()
            self.download_task = asyncio.create_task(self.download_worker(start_frame_nr=start_frame_nr))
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
    
    async def download_worker(self, start_frame_nr=0):
        print('[Client] DASH download worker started!')
        self.is_running = True

        INT_SIZE = struct.calcsize('i') # 4

        sever_addr = f'{self.config.WEB_PROTOCOL}://{self.config.SERVER_IP}:{self.config.DASH_PORT}'

        selected_rep = self.abr_controller.select_representation_by_level(0)
        cc_time = time.time()
        cc_unit = 1 # 1 second

        wait_time = 0.1

        frame_nr = start_frame_nr
        is_first_seg = True
        cur_seg_idx = 0
        start_frame_idx = start_frame_nr % self.total_num_frames

        reference_segments = self.representations[0].segments
        for i, segment_info in enumerate(reference_segments):
            segment_start_frame = segment_info['startNumber']
            segment_end_frame = segment_start_frame + segment_info['duration']

            if start_frame_idx >= segment_start_frame and start_frame_idx < segment_end_frame:
                cur_seg_idx = i
                break

        async with aiohttp.ClientSession() as session:
            try:
                while self.is_running:
                    if not self.loop and cur_seg_idx >= self.total_num_segments:
                        print("[Client] Reached end of content (looping disabled).")
                        break

                    current_seg_to_fetch = cur_seg_idx % self.total_num_segments
                    current_buffered_frames = self.get_buffer_size()
                    if current_buffered_frames < self.max_buf_size:
                        f_start_ts = time.time()

                        # Get Representation Level
                        current_bandwidth = self.bandwidth_meter.get_bandwidth_bps()
                        selected_rep = self.abr_controller.select_representation(current_bandwidth)
                        # if f_start_ts - cc_time > cc_unit:
                        #     selected_rep = self.abr_controller.select_representation(current_bandwidth)
                        #     cc_time = f_start_ts

                        segment_info = selected_rep.segments[current_seg_to_fetch]
                        segment_url = segment_info['media']
                        segment_start_frame = segment_info['startNumber']

                        # Download segment
                        full_url = f"{sever_addr}/{segment_url.lstrip('/')}"
                        download_start = time.time()
                        async with session.get(full_url) as response:
                            response.raise_for_status()
                            data = await response.read()
                        download_end = time.time()

                        # Update Bandwidth Meter
                        download_time = download_end - download_start
                        if download_time > 0:
                            segment_bps = (len(data) * 8) / download_time
                            self.bandwidth_meter.update(segment_bps)
                        else:
                            segment_bps = 0

                        # Unpack segment
                        try:
                            with io.BytesIO(data) as f:
                                read_header = f.read(12)
                                unpacked_header = struct.unpack('<3i', read_header)
                                start_nr = unpacked_header[0]
                                num_frames = unpacked_header[1]

                                header_offsets_size = INT_SIZE * num_frames
                                header_offsets_format = f'<{num_frames}i'
                                read_header_offsets = f.read(header_offsets_size)
                                unpacked_header_offsets = struct.unpack(header_offsets_format, read_header_offsets)

                                for i in range(num_frames):
                                    cur_frame_idx = start_nr + i
                                    if is_first_seg and cur_frame_idx < start_frame_idx:
                                        continue

                                    f.seek(unpacked_header_offsets[i])
                                    if i < num_frames - 1:
                                        target_frame_len = unpacked_header_offsets[i+1] - unpacked_header_offsets[i]
                                        frame_data = f.read(target_frame_len)
                                    else:
                                        frame_data = f.read()

                                    frame_pack = {
                                        'req_start_ts': f_start_ts, 
                                        'req_end_ts': download_end,
                                        'frame_nr': frame_nr,
                                        'frame_idx': cur_frame_idx,
                                        'estimated_bw': current_bandwidth,
                                        'frame_len': len(frame_data),
                                        'frame_bps': segment_bps,
                                        'quality': selected_rep.id, # Representation 객체에서 ID 가져오기
                                        'protocol':'dash',
                                        'data': frame_data
                                    }

                                    self.download_buf.append(frame_pack)
                                    frame_nr += 1

                                    await asyncio.sleep(0)

                                self.last_downloaded_frame_nr = frame_nr
                        except struct.error as e:
                            print(f"[Client] Error unpacking segment: {e}")
                        except Exception as e:
                             print(f"[Client] General error during unpack: {e}")

                        is_first_seg = False
                        cur_seg_idx += 1
                    else:
                        await asyncio.sleep(wait_time)

            except asyncio.CancelledError:
                print('[Client] Download worker stop requested!')
            finally:
                self.is_running = False
                print('[Client] DASH download task stopped!')