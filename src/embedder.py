from typing import List
import os
import time
import logging

class Embedder:
    def __init__(self, provider: str = "openai", model: str = "text-embedding-3-small"):
        self.provider = "openai" # Force OpenAI as requested
        self.model = model
        
        from openai import OpenAI
        self.client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        # Handle empty batch
        if not texts:
            return []
        
        # Filter out None, empty strings, and whitespace-only strings
        # Keep track of original indices for proper alignment
        valid_texts = []
        valid_indices = []
        for i, text in enumerate(texts):
            if text and isinstance(text, str) and text.strip():
                valid_texts.append(text.strip())
                valid_indices.append(i)
            else:
                logging.warning(f"Skipping invalid text at index {i}: {repr(text)}")
        
        if not valid_texts:
            logging.error("No valid texts to embed after filtering")
            return [[0.0] * 1536] * len(texts)  # Return zero vectors for all
        
        # OpenAI has a limit of ~2048 inputs per request, but we'll use smaller batches
        max_batch_size = 500
        all_embeddings = {}
        
        try:
            for batch_start in range(0, len(valid_texts), max_batch_size):
                batch_end = min(batch_start + max_batch_size, len(valid_texts))
                batch_texts = valid_texts[batch_start:batch_end]
                
                response = self.client.embeddings.create(
                    input=batch_texts,
                    model=self.model
                )
                
                # Map embeddings back to their original indices
                for j, embedding_data in enumerate(response.data):
                    original_idx = valid_indices[batch_start + j]
                    all_embeddings[original_idx] = embedding_data.embedding
            
            # Build final result with zero vectors for invalid texts
            result = []
            for i in range(len(texts)):
                if i in all_embeddings:
                    result.append(all_embeddings[i])
                else:
                    result.append([0.0] * 1536)  # Zero vector for invalid text
            
            return result
            
        except Exception as e:
            print(f"Error embedding batch: {e}")
            raise e
