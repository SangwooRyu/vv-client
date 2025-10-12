
import asyncio
import signal
import threading
from sshkeyboard import listen_keyboard

from config import Config
from renderer import Renderer
from comm_manager import CommManager
from result_writer import ResultWriter

async def main(config):
    print("[Client] Starting VV Client")
    test_mode = config.TEST_MODE

    # Communication Manager
    result_writer = ResultWriter(config)
    comm_manager = CommManager(config, result_writer)
    renderer = Renderer(config, result_writer)

    def handler(signum, frame):
        print('[Client] Cleaning Resources..')
        del renderer
        print('[Client] Exit Renderer!')
    signal.signal(signal.SIGINT, handler)

    async def on_keyboard_press(key):
        if key == '0':
            await comm_manager.switch_mode('dash')
        elif key == '1':
            await comm_manager.switch_mode('webrtc')

    def start_keyboard_listener():
        listen_keyboard(on_press=on_keyboard_press)

    listener_thread = threading.Thread(target=start_keyboard_listener, daemon=True)
    listener_thread.start()

    status = await comm_manager.load_comm_modules()
    if not status:
        exit()
    await comm_manager.start(start_idx=0)

    # Rendering Loop
    while True:
        data, dsize = comm_manager.get_next_frame()
        if data:
            renderer.decode(data, dsize)
        renderer.render()
        await asyncio.sleep(0.01)

if __name__ == "__main__":
    config = Config()

    asyncio.run(main(config))