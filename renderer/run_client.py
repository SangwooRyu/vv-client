
import asyncio
import signal

from config import Config
from renderer import Renderer
from comm_manager import CommManager

async def main(config):
    print("[Client] Starting VV Client")
    test_mode = config.TEST_MODE

    # Communication Manager
    comm_manager = CommManager(config)
    renderer = Renderer(config)

    def handler(signum, frame):
        print('[Client] Cleaning Resources..')
        del renderer
        print('[Client] Exit Renderer!')
    signal.signal(signal.SIGINT, handler)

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

if __name__ == "__main__":
    config = Config()

    asyncio.run(main(config))