

class ABRController:
    def __init__(self, representations):
        self.reps = sorted(representations, key=lambda r: r.bandwidth)

    def select_representation(self, current_bandwidth_bps):
        usable_bandwidth = current_bandwidth_bps * 0.8
        
        best_rep = self.reps[0]
        for rep in self.reps:
            if rep.bandwidth <= usable_bandwidth:
                best_rep = rep
            else:
                break
        
        # print(f"  [ABR Ctrl] Usable BW: {usable_bandwidth/1e6:.2f} Mbps -> "
        #       f"Selected Quality: '{best_rep.id}' ({best_rep.bandwidth/1e6:.2f} Mbps)")
        return best_rep
    
    def select_representation_by_level(self, level):
        return self.reps[level]