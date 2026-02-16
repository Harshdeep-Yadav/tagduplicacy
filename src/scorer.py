from .models import Tag, Cluster
import math
import re

class Scorer:
    def __init__(self):
        self.weights = {
            "story_count": 0.4,
            "complexity": 0.2, # length/cleanliness
            "age": 0.15,
            "editorial": 0.15,
            "traffic": 0.1
        }

    def calculate_complex_score(self, tag: Tag) -> float:
        # Penalize underscore/hyphen if not standard slug
        # Reward Title Case
        score = 0
        if tag.name.istitle():
            score += 1.0
        if "_" in tag.name:
            score -= 0.5
        if "-" in tag.name: 
            score -= 0.5 # debatable, context dependent
        
        # Penalize ALL CAPS unless acronym
        if tag.name.isupper() and len(tag.name) > 4:
            score -= 1.0
            
        return score

    def score_tag(self, tag: Tag) -> float:
        # Logarithmic scale for story count to avoid dominance of huge tags
        count_score = math.log1p(tag.story_count)
        
        complexity = self.calculate_complex_score(tag)
        
        # Age: older might be better (authority) or worse (legacy junk). 
        # Requirement says "Existing authority signals". Let's assume older is better for stability.
        # But for now, let's stick to the prompt formula more closely.
        
        # Formula from prompt:
        # 0.4 * log(story_count + 1) + 0.2 * slug_cleanliness + ...
        
        total_score = (self.weights["story_count"] * count_score) + \
                      (self.weights["complexity"] * complexity)
        
        return total_score

    def select_canonical(self, cluster: Cluster) -> Tag:
        best_tag = None
        max_score = -float('inf')
        
        for tag in cluster.tags:
            score = self.score_tag(tag)
            if score > max_score:
                max_score = score
                best_tag = tag
                
        # Conflict resolution: if score gap is tiny, prefer shortest length (general)
        # or most recent? Prompt says "Highest score = canonical".
        # Let's stick to score.
        
        return best_tag
