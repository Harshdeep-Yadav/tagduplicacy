from .models import Cluster, Tag, TagType
from typing import List
import re

class SafetyRuleEngine:
    def validate_cluster(self, cluster: Cluster) -> List[str]:
        flags = []
        tags = cluster.tags
        
        # Rule 1: Numeric Conflict (e.g. 780 vs 1080)
        numbers = set()
        for t in tags:
            nums = re.findall(r'\d+', t.name)
            for n in nums:
                numbers.add(n)
        
        if len(numbers) > 1:
            # Check if they are compatible or conflict (e.g. "iPhone 15" vs "iPhone 14")
            # This is a broad check. 
            flags.append("NUMERIC_CONFLICT")
            
        # Rule 2: Year Mismatch
        years = set()
        for t in tags:
            ys = re.findall(r'\b(19|20)\d{2}\b', t.name)
            for y in ys:
                years.add(int(y))
        
        if len(years) > 1:
            flags.append("YEAR_MISMATCH")

        # Rule 3: Type Mismatch (e.g. Person vs Event)
        types = set(t.tag_type for t in tags if t.tag_type != TagType.UNKNOWN)
        if len(types) > 1:
            flags.append(f"TYPE_MISMATCH: {types}")
            
        # Rule 4: Cluster Size
        if len(tags) > 150:
            flags.append("LARGE_CLUSTER")
            
        return flags
