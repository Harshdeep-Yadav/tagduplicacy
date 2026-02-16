import argparse
import logging
import json
import asyncio
from typing import List, Dict
from datetime import datetime
import os
from tqdm import tqdm
from dotenv import load_dotenv

from .db_adapter import DBAdapter
from .embedder import Embedder
from .vector_store import VectorStore
from .clusterer import Clusterer
from .scorer import Scorer
from .safety_rules import SafetyRuleEngine
from .normalizer import classify_tag_type, normalize_tag
from .models import Tag, TagType, MergeProposal, Cluster
from .merger import Merger

# Load environment variables
load_dotenv()

# Configure logging
os.makedirs("logs", exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("logs/execution.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class TagCleanupTool:
    def __init__(self, publisher_id: int, dry_run: bool = True):
        self.publisher_id = publisher_id
        self.dry_run = dry_run
        
        # Load env vars
        self.db_dsn = os.getenv("DATABASE_URL")
        self.openai_key = os.getenv("OPENAI_API_KEY")
        self.embedding_provider = os.getenv("EMBEDDING_PROVIDER", "openai")

        # Debug logging for environment variables
        masked_dsn = self.db_dsn.split("@")[-1] if self.db_dsn else "None"
        masked_key = f"{self.openai_key[:8]}...{self.openai_key[-4:]}" if self.openai_key else "None"
        
        logging.info(f"Environment Config:")
        logging.info(f" - DATABASE_URL: ...@{masked_dsn}")
        logging.info(f" - OPENAI_API_KEY: {masked_key}")
        logging.info(f" - EMBEDDING_PROVIDER: {self.embedding_provider}")

        if not self.openai_key and self.embedding_provider == "openai":
            logging.error("CRITICAL: OPENAI_API_KEY is missing but provider is set to 'openai'")
        
        self.db = DBAdapter(self.db_dsn)
        self.embedder = Embedder(provider=self.embedding_provider)
        self.vector_store = VectorStore(f"publisher_{publisher_id}")
        self.scorer = Scorer()
        self.safety_engine = SafetyRuleEngine()
        self.merger = Merger(self.db)

    def run(self):
        logger.info(f"Starting Tag Cleanup for Publisher {self.publisher_id}")
        
        # 1. Extraction
        logger.info("Extracting tags from DB...")
        tags = self.db.fetch_tags(self.publisher_id)
        logger.info(f"Fetched {len(tags)} tags.")
        
        # 2. Normalization & Classification
        logger.info("Normalizing and classifying tags...")
        tag_map = {t.id: t for t in tags}
        for t in tags:
            t.normalized_name = normalize_tag(t.name)
            t.tag_type = classify_tag_type(t.name)
            
        # 3. Embedding (Batched)
        batch_size = 500
        logger.info("Generating embeddings...")
        for i in tqdm(range(0, len(tags), batch_size)):
            batch = tags[i:i+batch_size]
            texts = [t.name for t in batch]
            embeddings = self.embedder.embed_batch(texts)
            self.vector_store.upsert_tags(batch, embeddings)
            
        # 4. Clustering
        logger.info("Building similarity graph...")
        clusterer = Clusterer(self.vector_store, tag_map)
        clusterer.build_graph(tags) 
        
        clusters = clusterer.find_clusters()
        logger.info(f"Found {len(clusters)} potential clusters.")
        
        # 5. Safety & Scoring
        proposals = []
        rejected_clusters = []
        for cluster in clusters:
            flags = self.safety_engine.validate_cluster(cluster)
            cluster.risk_flags = flags
            
            if flags:
                logger.warning(f"Cluster {cluster.id} flagged: {flags}")
                rejected_clusters.append(cluster)
                continue

            canonical = self.scorer.select_canonical(cluster)
            duplicates = [t for t in cluster.tags if t.id != canonical.id]
            
            if not duplicates:
                continue
                
            proposal = MergeProposal(
                canonical_tag=canonical,
                duplicate_tags=duplicates,
                total_stories_affected=sum(t.story_count for t in duplicates),
                confidence_score=0.95,
                reasoning="Score based selection"
            )
            proposals.append(proposal)
            
        # 6. Reporting / Execution
        if self.dry_run:
            self.generate_report(tags, proposals, rejected_clusters, clusterer)
        else:
            self.execute_merges(proposals)
            
    def generate_report(self, all_tags: List[Tag], proposals: List[MergeProposal], rejected_clusters: List[Cluster], clusterer: Clusterer):
        import csv
        
        # 1. JSON Report (Existing)
        report_path_json = "logs/dry_run_report.json"
        summary = {
            "timestamp": datetime.now().isoformat(),
            "publisher_id": self.publisher_id,
            "total_clusters": len(proposals),
            "proposals": [p.model_dump() for p in proposals]
        }
        with open(report_path_json, "w") as f:
            json.dump(summary, f, indent=2, default=str)
        logger.info(f"Dry run report (JSON) saved to {report_path_json}")

        # 2. CSV Report (New)
        report_path_csv = "logs/dry_run_report.csv"
        
        # Map to find what happened to each tag
        tag_status = {} # tag_id -> {status, target, target_stories, reason, similarity}
        
        # First, mark all as "No Duplicates"
        for t in all_tags:
            tag_status[t.id] = {
                "tag": t,
                "status": "No Duplicates",
                "target": "",
                "target_stories": "",
                "similarity": "",
                "reason": "Safe/No semantic clusters found"
            }
        
        # Then update with Approved Merges
        for p in proposals:
            can = p.canonical_tag
            # Mark canonical
            tag_status[can.id].update({
                "status": "Kept (Canonical)",
                "reason": f"Selected as canonical for cluster with {len(p.duplicate_tags)} duplicates"
            })
            
            # Mark duplicates
            for dup in p.duplicate_tags:
                # Try to get similarity from graph
                sim = ""
                if clusterer.graph.has_edge(can.id, dup.id):
                    sim = f"{clusterer.graph[can.id][dup.id]['weight'] * 100:.2f}%"
                
                tag_status[dup.id].update({
                    "status": "Will Merge",
                    "target": can.name,
                    "target_stories": can.story_count,
                    "similarity": sim,
                    "reason": p.reasoning
                })
        
        # Then update with Rejected Clusters
        for rc in rejected_clusters:
            reason = f"Rejected: {', '.join(rc.risk_flags)}"
            for t in rc.tags:
                tag_status[t.id].update({
                    "status": "Rejected Cluster",
                    "reason": reason
                })

        # Write CSV
        headers = [
            "Tag Name", "Story Count", "Created At", "Status", 
            "Merge To Tag", "Merge To Story Count", "Similarity %", "Reason"
        ]
        
        with open(report_path_csv, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            
            for tid in sorted(tag_status.keys()):
                info = tag_status[tid]
                tag = info["tag"]
                writer.writerow([
                    tag.name,
                    tag.story_count,
                    tag.created_at,
                    info["status"],
                    info["target"],
                    info["target_stories"],
                    info["similarity"],
                    info["reason"]
                ])
                
        logger.info(f"Dry run report (CSV) saved to {report_path_csv}")

    def execute_merges(self, proposals: List[MergeProposal]):
        logger.info("Starting Execution Mode...")
        # 1. Create Backup
        backup_file = self.merger.create_backup(proposals)
        logger.info(f"Backup created at: {backup_file}")
        
        # 2. Execute
        self.merger.execute_merge_batch(proposals)
        logger.info("Execution Finished.")

    def run_rollback(self, backup_file: str):
        self.merger.rollback(backup_file)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Bold CMS Tag Cleanup Tool")
    parser.add_argument("--publisher", type=int, required=True, help="Publisher ID")
    parser.add_argument("--dry-run", action="store_true", help="Run in dry-run mode")
    parser.add_argument("--execute", action="store_true", help="Execute merges (Destructive)")
    parser.add_argument("--rollback", type=str, help="Rollback from backup file")
    
    args = parser.parse_args()
    
    tool = TagCleanupTool(args.publisher, dry_run=not args.execute)
    
    try:
        if args.rollback:
            tool.run_rollback(args.rollback)
        else:
            tool.run()
    finally:
        if hasattr(tool.vector_store, 'close'):
            tool.vector_store.close()
