from qdrant_client import QdrantClient
from qdrant_client.http import models
from typing import List, Dict, Any
from .models import Tag
import uuid

class VectorStore:
    def __init__(self, collection_name: str, vector_size: int = 1536):
        # Use local persistent storage to avoid Docker dependency
        self.client = QdrantClient(path="./qdrant_data")
        # self.client = QdrantClient(
        #     url="http://localhost:6333",
        #     api_key=""
        # )
        self.collection_name = collection_name
        self.vector_size = vector_size
        self._ensure_collection()

    def _ensure_collection(self):
        try:
            self.client.get_collection(self.collection_name)
        except Exception:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=self.vector_size,
                    distance=models.Distance.COSINE
                )
            )

    def upsert_tags(self, tags: List[Tag], embeddings: List[List[float]]):
        points = []
        for tag, vector in zip(tags, embeddings):
            points.append(models.PointStruct(
                id=tag.id,  # using integer ID directly
                vector=vector,
                payload={
                    "name": tag.name,
                    "slug": tag.slug,
                    "story_count": tag.story_count,
                    "tag_type": tag.tag_type,
                    "normalized_name": tag.normalized_name
                }
            ))
            
        self.client.upsert(
            collection_name=self.collection_name,
            points=points
        )

    def search_similar(self, tag_id: int, limit: int = 15) -> List[Dict[str, Any]]:
        # Retrieve vector for tag_id
        # Qdrant allows searching by ID if we stored it as point ID
        # But `search` expects a query vector. 
        # Alternatively, `retrieve` gets the point, then we can search.
        
        # 1. Get the vector for the source tag
        points = self.client.retrieve(
            collection_name=self.collection_name,
            ids=[tag_id],
            with_vectors=True
        )
        
        if not points:
            return []
            
        query_vector = points[0].vector
        
        # 2. Search for nearest neighbors using query_points
        search_result = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            limit=limit,
            with_payload=True
        )
        hits = search_result.points
        
        # Format results
        results = []
        for hit in hits:
            if hit.id == tag_id:
                continue # Skip self
                
            results.append({
                "id": hit.id,
                "score": hit.score,
                "payload": hit.payload
            })
            
        return results

    def close(self):
        """Gracefully close Qdrant client to avoid shutdown errors"""
        if hasattr(self.client, 'close'):
            try:
                self.client.close()
            except:
                pass  # Ignore errors during shutdown
