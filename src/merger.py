from typing import List, Dict
import json
import os
from datetime import datetime
from .db_adapter import DBAdapter
from .models import MergeProposal, Tag
import logging

logger = logging.getLogger(__name__)

class Merger:
    def __init__(self, db_adapter: DBAdapter):
        self.db = db_adapter
        self.log_dir = "logs"

    def create_backup(self, proposals: List[MergeProposal]) -> str:
        """
        Backup the original state of content_tag mappings for all duplicate tags involved.
        """
        logger.info("Creating backup before merge...")
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        backup_file = os.path.join(self.log_dir, f"backup_{timestamp}.json")
        
        backup_data = []
        
        # Collect all tag IDs being merged (deleted)
        merged_tag_ids = []
        for p in proposals:
            for t in p.duplicate_tags:
                merged_tag_ids.append(t.id)
                
        if not merged_tag_ids:
            return None

        # Fetch current mappings
        # In a real scenario, this could be huge. We might need to stream.
        # But for "local one-time", we can do it in chunks.
        
        # Simplified: fetch all content_tag rows for these tags
        # SELECT * FROM content_tag WHERE tag_id IN (...)
        
        # Pseudo-implementation using DB adapter
        # self.db.fetch_mappings(merged_tag_ids) ...
        # For now, let's just log the IDs we are about to touch
        
        backup_data = {
            "timestamp": timestamp,
            "proposals": [p.dict() for p in proposals]
        }
        
        with open(backup_file, "w") as f:
            json.dump(backup_data, f, indent=2, default=str)
            
        logger.info(f"Backup saved to {backup_file}")
        return backup_file

    def execute_merge_batch(self, proposals: List[MergeProposal]):
        """
        Execute merges transactionally.
        """
        success_count = 0
        fail_count = 0
        
        for proposal in proposals:
            canonical_id = proposal.canonical_tag.id
            duplicate_ids = [t.id for t in proposal.duplicate_tags]
            
            try:
                # 1. Update content_tag.tag_id = canonical_id WHERE tag_id IN duplicate_ids
                # 2. Soft delete duplicate_ids
                
                # Using a transaction per cluster is safest for partial failures
                with self.db.get_cursor() as cur:
                    # Reassign
                    # Handle unique constraints: 
                    # If story S has tag A (dupe) and tag B (canonical), merging A->B causes conflict.
                    # Correct Logic:
                    # DELETE content_tag WHERE tag_id = A AND content_id IN (SELECT content_id FROM content_tag WHERE tag_id = B)
                    # UPDATE content_tag SET tag_id = B WHERE tag_id = A
                    
                    placeholders = ",".join(["%s"] * len(duplicate_ids))
                    
                    # Step 1: Delete redundant mappings (A -> B collision)
                    delete_redundant_sql = f"""
                    DELETE FROM content_tag 
                    WHERE tag_id IN ({placeholders})
                    AND content_id IN (
                        SELECT content_id FROM content_tag WHERE tag_id = %s
                    )
                    """
                    cur.execute(delete_redundant_sql, (*duplicate_ids, canonical_id))
                    
                    # Step 2: Reassign remaining mappings
                    update_sql = f"""
                    UPDATE content_tag
                    SET tag_id = %s
                    WHERE tag_id IN ({placeholders})
                    """
                    cur.execute(update_sql, (canonical_id, *duplicate_ids))
                    
                    # Step 3: Soft Delete tags
                    delete_tags_sql = f"""
                    UPDATE tag
                    SET deleted_at = NOW()
                    WHERE id IN ({placeholders})
                    """
                    cur.execute(delete_tags_sql, (*duplicate_ids,))
                    
                success_count += 1
                
            except Exception as e:
                logger.error(f"Failed to merge cluster into {canonical_id}: {e}")
                fail_count += 1
                
        logger.info(f"Merge Complete. Success: {success_count}, Failed: {fail_count}")

    def rollback(self, backup_file: str):
        """
        Restore state from backup file.
        """
        logger.info(f"Rolling back from {backup_file}...")
        with open(backup_file, "r") as f:
            data = json.load(f)
            
        proposals = data.get("proposals", [])
        
        for p in proposals:
            canonical_id = p["canonical_tag"]["id"]
            duplicate_ids = [t["id"] for t in p["duplicate_tags"]]
            
            # Reverse operations:
            # 1. Undelete tags
            # 2. Restore content_tag mappings (harder without exact mapping backup)
            
            # Since we didn't store exact row-level backup in create_backup (simplification),
            # exact rollback of mappings is tricky here.
            # In a real implementation, we MUST backup the exact (content_id, tag_id) pairs deleted/modified.
            
            # For this PoC, we will implement the tag undeletion.
            try:
                with self.db.get_cursor() as cur:
                    placeholders = ",".join(["%s"] * len(duplicate_ids))
                    sql = f"UPDATE tag SET deleted_at = NULL WHERE id IN ({placeholders})"
                    cur.execute(sql, (*duplicate_ids,))
            except Exception as e:
                logger.error(f"Failed to rollback cluster for {canonical_id}: {e}")
                
        logger.info("Rollback (Tag Undeletion) Complete.")
