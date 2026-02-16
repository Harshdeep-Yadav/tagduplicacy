import psycopg2
from typing import List, Dict, Optional
from datetime import datetime
from contextlib import contextmanager
from .models import Tag, TagType
import os

class DBAdapter:
    def __init__(self, dsn: str):
        self.dsn = dsn

    @contextmanager
    def get_cursor(self):
        conn = psycopg2.connect(self.dsn)
        try:
            yield conn.cursor()
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def fetch_tags(self, publisher_id: int) -> List[Tag]:
        query = """
        SELECT 
            t.id, t.name, t.slug, COUNT(ct.content_id), t.created_at
        FROM tag t
        LEFT JOIN content_tag ct ON ct.tag_id = t.id
        LEFT JOIN content c 
            ON c.id = ct.content_id
            AND c.deleted_at IS NULL
            AND c.content_type = 'story'
        WHERE t.publisher_id = %s
        GROUP BY t.id
        """
        
        tags = []
        with self.get_cursor() as cur:
            cur.execute(query, (publisher_id,))
            for row in cur.fetchall():
                tag_id, name, slug, count, created_at = row
                tags.append(Tag(
                    id=tag_id,
                    name=name,
                    slug=slug,
                    story_count=count,
                    created_at=created_at
                ))
        return tags

    def fetch_story_titles_batch(self, tag_ids: List[int], limit: int = 5) -> Dict[int, List[str]]:
        """
        Fetch up to `limit` story titles for a list of tag_ids.
        Returns a dict mapping tag_id -> list of titles.
        """
        if not tag_ids:
            return {}
            
        placeholders = ','.join(['%s'] * len(tag_ids))
        query = f"""
        SELECT ct.tag_id, c.headline 
        FROM content_tag ct
        JOIN content c ON c.id = ct.content_id
        WHERE ct.tag_id IN ({placeholders})
        AND c.deleted_at IS NULL
        LIMIT {limit * len(tag_ids)} 
        """
        # Note: LIMIT is approximate here, doing exact per-tag limit in SQL is harder without window functions
        # For simplicity, we fetch a batch and filter in python if needed, or window function:
        # ROW_NUMBER() OVER (PARTITION BY tag_id ORDER BY c.published_at DESC)
        
        query_window = f"""
        SELECT tag_id, headline FROM (
            SELECT ct.tag_id, c.headline,
            ROW_NUMBER() OVER (PARTITION BY ct.tag_id ORDER BY c.updated_at DESC) as rn
            FROM content_tag ct
            JOIN content c ON c.id = ct.content_id
            WHERE ct.tag_id IN ({placeholders})
            AND c.deleted_at IS NULL
        ) sub
        WHERE rn <= %s
        """

        results = {}
        with self.get_cursor() as cur:
            cur.execute(query_window, (*tag_ids, limit))
            for tag_id, headline in cur.fetchall():
                if tag_id not in results:
                    results[tag_id] = []
                results[tag_id].append(headline)
        return results

    # def soft_delete_tag(self, tag_id: int):
    #     query = "UPDATE tag SET deleted_at = NOW() WHERE id = %s"
    #     with self.get_cursor() as cur:
    #         cur.execute(query, (tag_id,))

    def remap_stories(self, old_tag_id: int, new_tag_id: int):
        # Update content_tag to point to new tag
        # Handle conflicts: if a story has BOTH tags, we might get a unique constraint violation
        # Strategy: 
        # 1. Update where new_tag doesn't exist for that content
        # 2. Delete old mappings where new_tag already exists
        
        # This requires more careful SQL transaction logic in the main merger
        pass 
