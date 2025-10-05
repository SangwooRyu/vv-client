
# config.py
class Config:
    TEST_MODE = True
    INITIAL_MODE = 0 # 0 for DASH, 1 for WebRTC

    # Target data name to receive
    TARGET_DATA = 'phil9'
    TARGET_FPS = 30
    TARGET_BUFFER_SECOND = 10 # in second. So final buffer size will be TARGET_FPS * TARGET_BUFFER_SECOND
    MAX_FRAME_SIZE = 20 * 1024 * 1024

    WEB_PROTOCOL = 'http' # http or https
    SERVER_IP = '141.223.124.23' # {IP}
    DASH_PORT = 9000 # int
    WEBRTC_PORT = 9005 # int

    # c-shared library path (.dll for Windows, .so for linux)
    # ~/webrtc.dll
    WEBRTC_MODULE_PATH = 'D:/연구/NOMS2026/dev/vv-client/webrtc-module/webrtc.dll' 