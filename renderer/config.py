
# config.py
class Config:
    TEST_MODE = True
    INITIAL_MODE = 0 # 0 for DASH, 1 for WebRTC

    # Target data name to receive
    TARGET_DATA = 'phil9'
    MAX_FPS = 60 # actual video fps will be in MPD file
    TARGET_BUFFER_SECOND = 2 # in second. So final buffer size will be MAX_FPS * TARGET_BUFFER_SECOND
    MAX_FRAME_SIZE = 20 * 1024 * 1024

    WEB_PROTOCOL = 'http' # http or https
    SERVER_IP = '141.223.124.23' # {IP}
    DASH_PORT = 9000 # int
    WEBRTC_PORT = 9005 # int

    # c-shared library path (.dll for Windows, .so for linux)
    # ~/webrtc.dll
    WEBRTC_MODULE_PATH = 'D:/연구/NOMS2026/dev/vv-client/webrtc_module/webrtc.dll' 

    # Protocol Switch Config
    SWITCH_BUFFER_THRES = 3
    SWITCH_TIMEOUT = 5.0
    # Interaction Threshold
    CAM_TRANSL_THRES = 100.0
    CAM_ROT_THRES = 15.0
    # Network Threshold
    BW_THRES = 200.0
    # Idle Threshold
    IDLE_THRES = 5.0
    # To calculate camera movement
    CAM_UPDATE_INTERVAL = 0.5

    # Renderer config
    BBOX_UPDATE_INTERVAL = 30