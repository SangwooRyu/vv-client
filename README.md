# Volumetric Video Streaming – Client

Client implementation of a point cloud video streaming
system supporting both WebRTC and DASH, with dynamic
protocol switching.

Server: [vv-server](https://github.com/SangwooRyu/vv-server)

## How to Run

```sh
python -m pip install numpy open3d DracoPy aiohttp

cd webrtc_module
go build -buildmode=c-shared -o webrtc.dll .
# Linux: go build -buildmode=c-shared -o webrtc.so .
cd ..
```

Set `SERVER_IP`, `WEBRTC_MODULE_PATH`, and `TARGET_DATA` in [`renderer/config.py`](renderer/config.py).

```sh
cd renderer
python run_client.py
```

## Acknowledgements

Parts of the WebRTC implementation were adapted from
[pc-webrtc-m2m](https://github.com/idlab-discover/pc-webrtc-m2m).
