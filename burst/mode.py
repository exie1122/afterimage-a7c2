"""Host-side selection of an experimental still-capture request."""
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class CaptureMode:
    body: str
    firmware: str
    shooting_mode: str
    shutter: str
    drive: str
    crop: str
    file_format: str


BURST15_MODE = CaptureMode("ILCE-7CM2", "2.01", "stills", "electronic", "Hi+",
                           "APS-C", "compressed RAW only")


def requested_fps(mode: CaptureMode, *, burst15: bool = False) -> Optional[int]:
    """Return an override for one request. None leaves the stock drive selection in control."""
    if burst15 and mode == BURST15_MODE:
        return 15
    return None
