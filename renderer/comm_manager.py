
import json
import time
import ctypes
import aiohttp
import xml.etree.ElementTree as ET

from dash_core.dash_module import DashModule
from dash_core.mpd_structure import Representation

COMM_MODE = {
    0: 'DASH',
    1: 'WebRTC'
}

# Manage communication
class CommManager:
    def __init__(self, config, result_writer=None):
        self.config = config

        # 0 for DASH, 1 for WebRTC
        self.prev_mode = config.INITIAL_MODE
        self.mode = config.INITIAL_MODE
        self.switch_ongoing = False

        self.result_writer = result_writer

        self.webrtc_module = None
        self.dash_module = None

        self.STRING_BUFFER_SIZE = 1024
        self.string_buffer = ctypes.create_string_buffer(self.STRING_BUFFER_SIZE) # for webrtc_module

        self.target_fps = config.MAX_FPS
        self.total_num_frames = 0
        self.latest_returned_frame_nr = -1

    # Load communication Modules and load content info (mpd)
    async def load_comm_modules(self):
        print('[Client] Loading communication modules..')
        self.load_webrtc_module()
        self.load_dash_module()
        status = await self.download_mpd()
        return status

    # Download MPD
    async def download_mpd(self):
        print('[Client] Downloading MPD file..')
        target_data = self.config.TARGET_DATA
        server_addr = f'{self.config.WEB_PROTOCOL}://{self.config.SERVER_IP}:{self.config.DASH_PORT}'

        async with aiohttp.ClientSession() as session:
            try:
                manifest_url = f'{server_addr}/{target_data}/manifest.mpd'
                async with session.get(manifest_url) as response:
                    response.raise_for_status()
                    manifest_text = await response.text()
            except aiohttp.ClientConnectorError:
                print(f"Connection failed. Is the server running at {server_addr}?")
                return False
            
            namespaces = {'ns': 'urn:mpeg:dash:schema:mpd:2011'}
            root = ET.fromstring(manifest_text)

            representations = []
            for rep_node in root.findall('.//ns:Representation', namespaces):
                rep_id = rep_node.get('id')
                bandwidth = int(rep_node.get('bandwidth'))
                template = rep_node.find('ns:FrameTemplate', namespaces).get('media')
                representations.append(Representation(rep_id, bandwidth, template))

            if not representations:
                print("No representations found in manifest.")
                return False
            
            self.target_fps = int(root.get('mediaFPS'))
            self.total_num_frames =  int(root.get('mediaDuration'))
            self.dash_module.set_content_info(representations, self.total_num_frames, self.target_fps)
            print('[Client] MPD file downloaded and content info is successfully parsed!')
            return True

    # Functions for webrtc
    def load_webrtc_module(self):
        lib_path = self.config.WEBRTC_MODULE_PATH

        try:
            self.webrtc_module = ctypes.CDLL(lib_path)
        except OSError as e:
            print(f"[Client] Failed to load webrtc library (webrtc.so): {e}")
            print(f"[Client] Trying with other format.. (dll): {e}")
            lib_path = lib_path.replace(".so", ".dll")
            try:
                self.webrtc_module = ctypes.CDLL(lib_path)
            except OSError as e2:
                print(f"[Client] Failed to load : {e2}")
                print(f"[Client] Exit client..")
                exit()

        self.webrtc_module.connect.argtypes = [ctypes.c_char_p]
        self.webrtc_module.connect.restype = ctypes.c_bool

        self.webrtc_module.getNextFrameSize.argtypes = []
        self.webrtc_module.getNextFrameSize.restype = ctypes.c_uint32

        self.webrtc_module.getNextFrameNr.argtypes = []
        self.webrtc_module.getNextFrameNr.restype = ctypes.c_uint32

        self.webrtc_module.getNextFrameStartTS.argtypes = []
        self.webrtc_module.getNextFrameStartTS.restype = ctypes.c_int64

        self.webrtc_module.getNextFrameEndTS.argtypes = []
        self.webrtc_module.getNextFrameEndTS.restype = ctypes.c_int64

        self.webrtc_module.getNextFrame.argtypes = [ctypes.c_char_p]
        self.webrtc_module.getNextFrame.restype = ctypes.c_uint32

        self.webrtc_module.getLastDownloadedFrameNr.argtypes = []
        self.webrtc_module.getLastDownloadedFrameNr.restype = ctypes.c_uint32

        self.webrtc_module.clearBuffer.argtypes = []

        self.webrtc_module.sendWSMessage.argtypes = [ctypes.c_char_p, ctypes.c_int32]

    def connect_webrtc(self):
        server_addr = f'{self.config.SERVER_IP}:{self.config.WEBRTC_PORT}'
        server_addr_c = ctypes.c_char_p(server_addr.encode('utf-8'))
        self.webrtc_module.connect(server_addr_c)

    def start_webrtc(self, start_idx):
        self.connect_webrtc()
        target_data = {
            'content_name': self.config.TARGET_DATA,
            'start_idx': start_idx
        }
        target_data_string = json.dumps(target_data)
        target_data_c = ctypes.c_char_p(target_data_string.encode('utf-8'))
        self.webrtc_module.sendWSMessage(target_data_c, 5)

    def stop_webrtc(self):
        # self.webrtc_module.clearBuffer()
        self.webrtc_module.clearConnection()

    # Functions for DASH
    def load_dash_module(self):
        self.dash_module = DashModule(self.config)

    # Functions for management
    async def start(self, start_idx=0):
        if self.mode == 0: # DASH
            await self.dash_module.start_dash(start_idx)
            print('[Client] Currently running with DASH')
        elif self.mode == 1: # WebRTC
            self.start_webrtc(start_idx)
            print('[Client] Currently running with WebRTC')

    async def stop(self):
        if self.mode == 0: # DASH
            await self.dash_module.stop_dash()
        elif self.mode == 1: # WebRTC
            self.stop_webrtc()

    async def stop_prev(self):
        if self.prev_mode == 0: # DASH
            await self.dash_module.stop_dash()
        elif self.prev_mode == 1: # WebRTC
            self.stop_webrtc()
            
    async def switch_mode(self, mode):
        if self.switch_ongoing:
            print('[Client] Already switch ongoing! Ignore new request..')
            return
        
        self.prev_mode = self.mode
        if mode == 0: # DASH request
            if self.mode == 0:
                print('[Client] Already DASH mode!')
                return
            self.mode = 0
        elif mode == 1: # WebRTC request
            if self.mode == 1:
                print('[Client] Already WebRTC mode!')
                return
            self.mode = 1
        else:
            print(f'[Client] Trying to change to invalid mode! Maintaining current mode {COMM_MODE[self.mode]}..')
            return
        self.switch_ongoing = True
        self.switch_start_time = time.time()
        print(f'[Client] Trying to change to mode {COMM_MODE[self.mode]}..')

        last_frame_nr = self._get_last_downloaded_frame_nr(self.prev_mode)
        await self.start(start_idx=last_frame_nr + 1)
        await self.stop_prev()
            
    def is_switch_ongoing(self):
        return self.switch_ongoing

    def get_current_mode(self):
        return self.mode
    
    def get_target_fps(self):
        return self.target_fps
    
    def get_network_metric(self):
        return {
            'bw': 800.0
        }
    
    def _get_last_downloaded_frame_nr(self, mode):
        if mode == 0:
            frame_nr = self.dash_module.get_last_downloaded_frame_nr()
            return frame_nr
        elif mode == 1:
            frame_nr = self.webrtc_module.getLastDownloadedFrameNr()
            return frame_nr

    def get_next_frame(self):
        data = None
        dsize = 0

        if self.mode == 0:
            data, dsize = self.dash_module.get_next_frame()

            if dsize <= 0 and self.is_switch_ongoing():
                dsize = self.webrtc_module.getNextFrameSize()
                if dsize > 0:
                    frame_nr = self.webrtc_module.getNextFrameNr()
                    frame_idx = self.webrtc_module.getNextFrameIdx()
                    start_ts = self.webrtc_module.getNextFrameStartTS()
                    end_ts = self.webrtc_module.getNextFrameEndTS()
                    frame_buffer = ctypes.create_string_buffer(dsize)
                    self.webrtc_module.getNextFrame(frame_buffer, dsize)
                    data = {
                        'data': frame_buffer.raw[:dsize],
                        'frame_nr': frame_nr,
                        'frame_idx': frame_idx,
                        'req_start_ts': start_ts / 1000.0,
                        'req_end_ts': end_ts / 1000.0,
                        'protocol':'webrtc',
                    }
            elif dsize > 0 and self.is_switch_ongoing():
                self.switch_ongoing = False
                self.switch_start_time = None

        elif self.mode == 1:
            dsize = self.webrtc_module.getNextFrameSize()
            if dsize > 0:
                frame_nr = self.webrtc_module.getNextFrameNr()
                frame_idx = self.webrtc_module.getNextFrameIdx()
                start_ts = self.webrtc_module.getNextFrameStartTS()
                end_ts = self.webrtc_module.getNextFrameEndTS()
                frame_buffer = ctypes.create_string_buffer(dsize)
                self.webrtc_module.getNextFrame(frame_buffer, dsize)
                data = {
                    'data': frame_buffer.raw[:dsize],
                    'frame_nr': frame_nr,
                    'frame_idx': frame_idx,
                    'req_start_ts': start_ts / 1000.0,
                    'req_end_ts': end_ts / 1000.0,
                    'protocol':'webrtc',
                }
                if self.is_switch_ongoing():
                    self.switch_ongoing = False
                    self.switch_start_time = None
        
            elif self.is_switch_ongoing():
                data, dsize = self.dash_module.get_next_frame()

        return data, dsize
    