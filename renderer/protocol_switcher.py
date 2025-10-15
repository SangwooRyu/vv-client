
import time
import numpy as np

class ProtocolSwitcher:
    DASH = 0
    WEBRTC = 1

    def __init__(self, config=None):
        self.config = config

        self.interaction_thres = {
            'trans_speed': self.config.CAM_TRANSL_THRES,
            'rot_speed': self.config.CAM_ROT_THRES,
        }
        self.network_thres = {
            'bw': self.config.BW_THRES
        }
        self.idle_threshold = self.config.IDLE_THRES
        self.last_switch_time = time.time()

        # For calculating camera movement metric
        self.cam_update_interval = self.config.CAM_UPDATE_INTERVAL
        self.cam_last_update_time = 0
        self.prev_extrinsic = None
        self.prev_distance = None
            
    def cam_movement_update(self, extrinsic):
        current_time = time.time()

        if current_time - self.cam_last_update_time < self.cam_update_interval:
            return False, {}
        
        if self.prev_extrinsic is None:
            self.last_update_time = current_time
            self.prev_extrinsic = extrinsic
            return False, {}
        
        dt = current_time - self.cam_last_update_time
        
        R_cur = extrinsic[:3, :3]
        t_cur = extrinsic[:3, 3]
        eye_cur = -np.dot(R_cur.T, t_cur)

        R_prev = self.prev_extrinsic[:3, :3]
        t_prev = self.prev_extrinsic[:3, 3]
        eye_prev = -np.dot(R_prev.T, t_prev)

        delta_R = np.dot(R_cur, R_prev.T)
        trace = np.trace(delta_R)
        theta_rad = np.arccos(np.clip((trace - 1) / 2.0, -1.0, 1.0))
        rot_speed = np.degrees(theta_rad) / dt

        move_dist = np.linalg.norm(eye_cur - eye_prev)
        trans_speed = move_dist / dt

        # print(f"Trans: {trans_speed:6.1f} u/s | Rot: {rot_speed:6.1f} deg/s")

        self.cam_last_update_time = current_time
        self.prev_extrinsic = extrinsic

        return True, {
            'trans_speed': trans_speed,
            'rot_speed': rot_speed
        }

    def check_interaction(self, cam_metric):
        trans_speed = cam_metric.get('trans_speed', 0)
        rot_speed = cam_metric.get('rot_speed', 0)

        if (trans_speed > self.interaction_thres['trans_speed'] or
                rot_speed > self.interaction_thres['rot_speed']):
            return True
        return False
    
    # Check if enough BW
    def check_network(self, net_metric):
        bw = net_metric.get('bw', 0)

        if (bw > self.network_thres['bw']):
            return True
        return False
    
    def decide_protocol(self, current_mode, cam_extrinsic, net_metric):
        cam_updated, cam_metric = self.cam_movement_update(cam_extrinsic)

        # If interaction
        if cam_updated:
            is_interacting = self.check_interaction(cam_metric)
            if is_interacting:
                self.last_switch_time = time.time()
                return self.WEBRTC
        
        # No interaction
        idle_duration = time.time() - self.last_switch_time

        if current_mode == self.WEBRTC:
            if idle_duration >= self.idle_threshold:
                if self.check_network(net_metric): # Switch to DASH if stable
                    return self.DASH
                else:
                    return self.WEBRTC

        if current_mode == self.DASH:
            if not self.check_network(net_metric): # Switch to WebRTC if not stable
                return self.WEBRTC
            else:
                return self.DASH
        
        return current_mode
            