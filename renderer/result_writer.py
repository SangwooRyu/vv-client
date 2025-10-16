
import time

class ResultWriter:
    def __init__(self, config=None):
        self.config = config
        
        with open('result/client_record.csv', 'w') as dr:
            dr.write(f"frame_nr;frame_idx;estimated_bw;bitrate;quality;protocol;start_ts;download_ts;end_ts;\n")

    def write_record(self, data):
        line = f"{data['frame_nr']};{data['frame_idx']};{data['estimated_bw']};{data['frame_bps']};{data['quality']};{data['protocol']};{data['req_start_ts']};{data['req_end_ts']};{data['end_ts']};\n"
        with open('result/client_record.csv', 'a') as rw:
            rw.write(line)