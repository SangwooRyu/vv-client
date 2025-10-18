

from collections import namedtuple

# Representation = namedtuple("Representation", ["id", "bandwidth", "template_url"])

class Representation:
    def __init__(self, rep_id, bandwidth, segments, frame_template_url):
        self.id = rep_id
        self.bandwidth = bandwidth
        self.frame_template_url = frame_template_url
        self.segments = segments
        # segments example: [{'media': '...', 'start': 0, 'duration': 60}, ...]