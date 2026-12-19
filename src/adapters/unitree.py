"""Replace these boundaries only after integration with the delivered hardware."""
class PendingDevice:
    def __init__(self, capability):
        if capability not in {"camera","microphone","speaker"}:
            raise ValueError("UNKNOWN_CAPABILITY")
        raise RuntimeError(f"REAL_LOCKED: G1 {capability} requires confirmed hardware, firmware, permissions and a tested adapter")
