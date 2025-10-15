
import time

class ResultWriter:
    def __init__(self, config=None):
        self.config = config
        
        with open('result/client_record.csv', 'w') as dr:
            dr.write(f"frame_nr;frame_idx;bandwidth;quality;protocol;start_ts;download_ts;end_ts;\n")

    def write_record(self, data):
        end_ts = time.time()
        line = f"{data['frame_nr']};{data['frame_idx']};{data['current_bw']};{data['quality']};{data['protocol']};{data['req_start_ts']};{data['req_end_ts']};{end_ts};\n"
        with open('result/client_record.csv', 'a') as rw:
            rw.write(line)