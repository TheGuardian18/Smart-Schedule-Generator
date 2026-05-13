from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, List, Set, Tuple

Day = int  # 0..6 (Lu..Do)

@dataclass(frozen=True)
class Block:
    code: str
    start_min: int
    end_min: int
    index: int

@dataclass(frozen=True)
class ProjectTemplate:
    name: str
    days: FrozenSet[Day]
    blocks: List[Block]

@dataclass(frozen=True)
class Resource:
    id: int
    name: str
    kind: str  # "person", "room", "equipment"

@dataclass(frozen=True)
class Activity:
    id: int
    title: str
    room_text: str
    teacher_text: str
    duration_blocks: int
    sessions_per_week: int
    required_resource_ids: FrozenSet[int]

@dataclass(frozen=True)
class Placement:
    day: Day
    start_block_index: int

@dataclass(frozen=True)
class Assignment:
    activity_id: int
    session_no: int
    placement: Placement

# Helper types
SlotKey = Tuple[int, int]  # (day, block_index)
ResourceSet = Set[int]
