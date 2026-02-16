import networkx as nx
from typing import List, Dict, Tuple
from .models import Tag, TagType, Cluster
from .vector_store import VectorStore
import logging

class Clusterer:
    def __init__(self, vector_store: VectorStore, tags: Dict[int, Tag]):
        self.vector_store = vector_store
        self.tags = tags  # Map id -> Tag object
        self.graph = nx.Graph()

    def get_threshold(self, tag_type: TagType) -> float:
        # Dynamic thresholds based on type safety
        if tag_type == TagType.PERSON:
            return 0.88
        elif tag_type == TagType.PRODUCT:
            return 0.90
        elif tag_type == TagType.ABSTRACT:
            return 0.93
        elif tag_type == TagType.EVENT:
            return 0.92
        else:
            return 0.92

    def build_graph(self, batch_tags: List[Tag]):
        """
        Builds a similarity graph for the given batch of tags.
        Nodes are tag IDs, edges are similarities exceeding threshold.
        """
        for tag in batch_tags:
            # Add node
            self.graph.add_node(tag.id, type=tag.tag_type)
            
            # Find neighbors
            neighbors = self.vector_store.search_similar(tag.id, limit=15)
            
            threshold = self.get_threshold(tag.tag_type)
            
            for n in neighbors:
                neighbor_id = n['id']
                score = n['score']
                
                # Retrieve neighbor object to check type match
                neighbor_tag = self.tags.get(neighbor_id)
                if not neighbor_tag:
                    continue
                    
                # Safety: Don't link if types are wildly different 
                # (e.g. PERSON vs EVENT) - simple check
                if tag.tag_type != TagType.UNKNOWN and neighbor_tag.tag_type != TagType.UNKNOWN:
                    if tag.tag_type != neighbor_tag.tag_type:
                        continue 
                
                if score >= threshold:
                    self.graph.add_edge(tag.id, neighbor_id, weight=score)

    def find_clusters(self) -> List[Cluster]:
        """
        Find connected components in the graph.
        Returns a list of Cluster objects.
        """
        components = list(nx.connected_components(self.graph))
        clusters = []
        
        for comp in components:
            if len(comp) < 2:
                continue
                
            cluster_tags = [self.tags[tid] for tid in comp if tid in self.tags]
            
            # Create cluster object
            c = Cluster(
                id=f"cluster_{min(comp)}",
                tags=cluster_tags
            )
            clusters.append(c)
            
        return clusters
