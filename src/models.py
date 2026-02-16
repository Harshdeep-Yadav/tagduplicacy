from pydantic import BaseModel, Field
from typing import List, Optional
from enum import Enum
from datetime import datetime

class TagType(str, Enum):
    PERSON = "PERSON"
    PRODUCT = "PRODUCT"
    EVENT = "EVENT"
    ABSTRACT = "ABSTRACT"
    UNKNOWN = "UNKNOWN"

class Tag(BaseModel):
    id: int
    name: str
    slug: Optional[str] = None
    story_count: int = 0
    created_at: Optional[datetime] = None
    tag_type: TagType = TagType.UNKNOWN
    normalized_name: Optional[str] = None
    
    class Config:
        frozen = False

class Cluster(BaseModel):
    id: str  # unique identifier for the cluster (e.g., uuid)
    tags: List[Tag]
    canonical_tag: Optional[Tag] = None
    score_gap: float = 0.0
    risk_flags: List[str] = Field(default_factory=list)

class MergeProposal(BaseModel):
    canonical_tag: Tag
    duplicate_tags: List[Tag]
    total_stories_affected: int
    confidence_score: float
    reasoning: str
