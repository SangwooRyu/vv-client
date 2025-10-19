
# config.py
class Config:
    TEST_MODE = True
    INITIAL_MODE = 0 # 0 for DASH, 1 for WebRTC

    TOTAL_FRAMES_TO_PLAY = 1800 # 60 second for 30 fps video -> 60 * 30
    TIMEOUT_SECONDS = 10.0 # timeout on the end of the video

    # Target data name to receive
    TARGET_DATA = 'phil9'
    MAX_FPS = 60 # renderer will try to play in MAX_FPS
    TARGET_BUFFER_SECOND = 3 # in second. So final buffer size will be MAX_FPS * TARGET_BUFFER_SECOND

    MAX_COMPRESSED_FRAME_SIZE = 5 * 1024 * 1024 # 3 MB, phil9 draco compressd file is near 2 MB (Microsoft Voxelized Upper Bodies - A Voxelized Point Cloud Dataset)
    MAX_DECODED_FRAME_SIZE = 20 * 1024 * 1024 # 10 MB, phil9 uncompressd file is near 8 MB (Microsoft Voxelized Upper Bodies - A Voxelized Point Cloud Dataset)
    # MAX_FRAME_SIZE = 20 * 1024 * 1024

    WEB_PROTOCOL = 'http' # http or https
    SERVER_IP = '141.223.124.23' # {IP}
    DASH_PORT = 9000 # int
    WEBRTC_PORT = 9005 # int

    # c-shared library path (.dll for Windows, .so for linux)
    # ~/webrtc.dll
    WEBRTC_MODULE_PATH = 'D:/연구/NOMS2026/dev/vv-client/webrtc_module/webrtc.dll' 

    # Protocol Switch Config
    USE_AUTO_SWITCH = False
    SWITCH_BUFFER_THRES = 3
    SWITCH_TIMEOUT = 5.0
    # Interaction Threshold
    CAM_TRANSL_THRES = 100.0
    CAM_ROT_THRES = 15.0
    # Network Threshold
    THROUGHPUT_THRES = 50.0 # Mbps
    LATENCY_THRES = 4.0 # second
    LOSS_RATE_THRES = 10.0 # %

    # Latency window size
    LATENCY_WINDOW_SIZE = 1.0
    # Idle Threshold
    IDLE_THRES = 5.0
    # To calculate camera movement
    CAM_UPDATE_INTERVAL = 0.5

    # Renderer config
    BBOX_UPDATE_INTERVAL = 30