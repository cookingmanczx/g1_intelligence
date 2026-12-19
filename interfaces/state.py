"""Proposed A/C telemetry contract. B does not report simulated pose as physical telemetry."""
from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel,Field,AwareDatetime,ConfigDict

class Pose(BaseModel):
    frame_id:str
    x_m:float
    y_m:float
    yaw_rad:float

class RobotState(BaseModel):
    model_config=ConfigDict(extra="forbid")
    protocol:Literal["1.0"]="1.0"
    robot_id:str
    at:AwareDatetime
    online:bool
    emergency_stop:bool|None
    motion_authority:Literal["unknown","denied","granted"]
    map_version:str|None
    pose:Pose|None
    point_id:str|None

class Progress(BaseModel):
    protocol:Literal["1.0"]="1.0"
    request_id:UUID
    tour_id:str
    at:AwareDatetime
    status:Literal["accepted","running","paused","done","cancelled","expired","rejected","failed"]
    fraction:float=Field(ge=0,le=1)
    error_code:str|None=None
    simulated:bool
