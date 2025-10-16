
import time
import asyncio
import signal
import threading
from sshkeyboard import listen_keyboard

from config import Config
from renderer import Renderer
from comm_manager import CommManager, COMM_MODE
from protocol_switcher import ProtocolSwitcher
from result_writer import ResultWriter

async def main(config):
    print("[Client] Starting VV Client")
    test_mode = config.TEST_MODE

    # Communication Manager
    protocol_switcher = ProtocolSwitcher(config)
    result_writer = ResultWriter(config)
    comm_manager = CommManager(config, result_writer)
    renderer = Renderer(config, result_writer)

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
    target_fps = comm_manager.get_target_fps()
    frame_duration = 1 / target_fps
    while True:
        start_time = time.time()

        data, dsize = comm_manager.get_next_frame()
        if data:
            renderer.decode(data, dsize)

        render_info = renderer.render()
        protocol_switcher.add_latency(render_info['latency'])

        switch_ongoing = comm_manager.is_switch_ongoing()
        if not switch_ongoing:
            cur_mode = comm_manager.get_current_mode()
            desired_mode = protocol_switcher.decide_protocol(cur_mode, renderer.get_view(), comm_manager.get_network_metric())
            if cur_mode != desired_mode:
                print(f'[Client] {COMM_MODE[desired_mode]} recommended!')
                await comm_manager.switch_mode(desired_mode)

        if render_info['frame_nr'] >= config.TOTAL_FRAMES_TO_PLAY:
            break

        if render_info['frame_nr'] > (config.TOTAL_FRAMES_TO_PLAY - 30):
            if time.time() - render_info['end_ts'] > config.TIMEOUT_SECONDS:
                break

        elapsed_time = time.time() - start_time
        sleep_time = frame_duration - elapsed_time
        if sleep_time > 0:
            await asyncio.sleep(sleep_time)

    await comm_manager.stop()
    renderer.stop()

    del comm_manager
    del renderer

    print('[Client] Finishing VV Client')

if __name__ == "__main__":
    config = Config()

    asyncio.run(main(config))