

class BandwidthMeter:
    def __init__(self, alpha=0.1):
        self.alpha = alpha
        self.bandwidth_bps = None
        self.result_writer = open('dash_output.csv', 'w')
        self.result_writer.write(f"frame_nr;bandwidth;quality;\n")
        self.result_writer.close()

    def update(self, download_time_sec, download_size_bytes):
        if download_time_sec > 0:
            current_bps = (download_size_bytes * 8) / download_time_sec
            if self.bandwidth_bps is None:
                self.bandwidth_bps = current_bps
            else:
                self.bandwidth_bps = (self.alpha * current_bps) + \
                                     ((1 - self.alpha) * self.bandwidth_bps)
            
            # print(f"[BW Meter] Current: {current_bps/1e6:.2f} Mbps, "
            #       f"Smoothed Avg: {self.get_bandwidth_bps()/1e6:.2f} Mbps")

    def get_bandwidth_bps(self):
        return self.bandwidth_bps if self.bandwidth_bps is not None else 0
    
    def write_record(self, frame_nr, bw, rep):
        line = f"{frame_nr};{bw};{rep};\n"
        with open('dash_record.csv', 'a') as rw:
            rw.write(line)

    def close_record(self):
        self.result_writer.close()