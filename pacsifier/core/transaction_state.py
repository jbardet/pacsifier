# Copyright 2018-2024 Lausanne University Hospital and University of Lausanne,
# Switzerland & Contributors

# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at

#     http://www.apache.org/licenses/LICENSE-2.0

# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Transaction state tracking module using JSON files for pipeline reliability."""

import os
import json
import hashlib
import platform
from datetime import datetime
from typing import Dict, List, Optional, Any
from pathlib import Path

# Platform-specific imports for file locking
if platform.system() == 'Windows':
    import msvcrt
else:
    import fcntl


class TransactionStateManager:
    """Manages transaction state using JSON files with atomic writes and file locking."""
    
    def __init__(self, state_dir: str):
        """Initialize transaction state manager.
        
        Args:
            state_dir: Directory path for storing transaction state files
        """
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        
        # Create subdirectories
        self.completed_dir = self.state_dir / "completed"
        self.completed_dir.mkdir(exist_ok=True)
        
        # Path to global failed instances log
        self.failed_instances_log = self.state_dir / "failed_instances.jsonl"
    
    def _lock_file(self, file_handle):
        """Lock a file for exclusive access (cross-platform)."""
        if platform.system() == 'Windows':
            try:
                # Lock 1 byte at position 0 (Windows file locking)
                msvcrt.locking(file_handle.fileno(), msvcrt.LK_LOCK, 1)
            except (IOError, OSError):
                # If locking fails, continue without lock (better than crashing)
                pass
        else:
            fcntl.flock(file_handle.fileno(), fcntl.LOCK_EX)
    
    def _unlock_file(self, file_handle):
        """Unlock a file (cross-platform)."""
        if platform.system() == 'Windows':
            try:
                msvcrt.locking(file_handle.fileno(), msvcrt.LK_UNLCK, 1)
            except (IOError, OSError):
                # If unlock fails, continue (file might not have been locked)
                pass
        else:
            fcntl.flock(file_handle.fileno(), fcntl.LOCK_UN)
    
    def _atomic_write_json(self, filepath: Path, data: Dict[str, Any]):
        """Write JSON data atomically using temp file + rename.
        
        Args:
            filepath: Target file path
            data: Dictionary to write as JSON
        """
        temp_filepath = filepath.with_suffix('.tmp')
        
        # Write to temporary file
        with open(temp_filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        # Atomic rename (overwrites existing file)
        os.replace(temp_filepath, filepath)
    
    def _read_json_with_lock(self, filepath: Path) -> Optional[Dict[str, Any]]:
        """Read JSON file with file locking.
        
        Args:
            filepath: Path to JSON file
            
        Returns:
            Dictionary containing JSON data, or None if file doesn't exist
        """
        if not filepath.exists():
            return None
        
        # Retry logic for Windows file locking issues
        max_retries = 3
        retry_delay = 0.1
        import time
        
        for attempt in range(max_retries):
            try:
                # On Windows, file locking can be problematic, so we use a simpler approach
                if platform.system() == 'Windows':
                    # Try reading with lock first
                    try:
                        with open(filepath, 'r', encoding='utf-8') as f:
                            self._lock_file(f)  # May fail silently on Windows
                            data = json.load(f)
                            self._unlock_file(f)
                            return data
                    except (IOError, OSError, PermissionError):
                        # If locking fails, try reading without lock
                        if attempt < max_retries - 1:
                            time.sleep(retry_delay * (attempt + 1))
                            continue
                        # Last attempt: read without lock
                        with open(filepath, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                        return data
                else:
                    # Unix/Linux: use normal read mode with locking
                    with open(filepath, 'r', encoding='utf-8') as f:
                        self._lock_file(f)
                        try:
                            data = json.load(f)
                        finally:
                            self._unlock_file(f)
                    return data
                    
            except (json.JSONDecodeError, IOError, OSError, PermissionError) as e:
                if attempt < max_retries - 1:
                    # Wait before retrying
                    time.sleep(retry_delay * (attempt + 1))
                    continue
                else:
                    # Last attempt failed, log error but don't crash
                    print(f"Error reading {filepath} after {max_retries} attempts: {e}")
                    # Final fallback: try reading without any locking
                    try:
                        with open(filepath, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                        return data
                    except Exception as final_error:
                        print(f"Final fallback also failed for {filepath}: {final_error}")
                        return None
        
        return None
    
    def _get_transaction_filepath(self, transaction_id: str) -> Path:
        """Get the filepath for a transaction state file."""
        return self.state_dir / f"{transaction_id}.json"
    
    def _get_transaction_log_filepath(self, transaction_id: str) -> Path:
        """Get the filepath for a transaction-specific log file."""
        return self.state_dir / f"{transaction_id}.log"
    
    def generate_transaction_id(self, study_uid: str, series_uid: str) -> str:
        """Generate a unique transaction ID from study and series UIDs.
        
        Args:
            study_uid: Study Instance UID
            series_uid: Series Instance UID
            
        Returns:
            SHA256 hash (first 16 characters) as transaction ID
        """
        combined = f"{study_uid}_{series_uid}"
        return hashlib.sha256(combined.encode()).hexdigest()[:16]
    
    def create_transaction(
        self,
        transaction_id: str,
        study_uid: str,
        series_uid: str,
        patient_id: str,
        sop_instance_uids: List[str],
        destination: str = 'pynetdicom',
        destination_config: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Create a new transaction with all instances marked as pending.
        
        Args:
            transaction_id: Unique transaction identifier
            study_uid: Study Instance UID
            series_uid: Series Instance UID
            patient_id: Patient ID
            sop_instance_uids: List of SOP Instance UIDs to track
            destination: Karnak destination type ('pynetdicom', 'kheops', 'shanoir')
            destination_config: Optional destination-specific configuration
            
        Returns:
            True if created successfully, False otherwise
        """
        filepath = self._get_transaction_filepath(transaction_id)
        
        # Check if transaction already exists
        if filepath.exists():
            return False
        
        # Initialize transaction state
        now = datetime.utcnow().isoformat() + 'Z'
        
        instances = {}
        for sop_uid in sop_instance_uids:
            instances[sop_uid] = {
                "sop_instance_uid": sop_uid,
                "status": "pending",
                "checksum": None,
                "retry_count": 0,
                "error_message": None,
                "created_at": now,
                "updated_at": now
            }
        
        transaction_data = {
            "transaction_id": transaction_id,
            "study_uid": study_uid,
            "series_uid": series_uid,
            "patient_id": patient_id,
            "expected_instances": len(sop_instance_uids),
            "status": "in_progress",
            "destination": destination,
            "destination_config": destination_config or {},
            "created_at": now,
            "updated_at": now,
            "instances": instances,
            "summary": {
                "completed": 0,
                "failed": 0,
                "pending": len(sop_instance_uids),
                "in_progress": 0
            }
        }
        
        # Write transaction state atomically
        try:
            self._atomic_write_json(filepath, transaction_data)
            
            # Write initial log entry
            self._append_to_transaction_log(
                transaction_id,
                {"event": "transaction_created", "timestamp": now, "expected_instances": len(sop_instance_uids)}
            )
            
            return True
        except Exception as e:
            print(f"Error creating transaction {transaction_id}: {e}")
            return False
    
    def update_instance_status(
        self,
        transaction_id: str,
        sop_instance_uid: str,
        status: str,
        checksum: Optional[str] = None,
        error_message: Optional[str] = None
    ) -> bool:
        """Update the status of a single instance atomically.
        
        Args:
            transaction_id: Transaction identifier
            sop_instance_uid: SOP Instance UID to update
            status: New status ('pending', 'in_progress', 'completed', 'failed')
            checksum: Optional checksum value
            error_message: Optional error message for failed status
            
        Returns:
            True if updated successfully, False otherwise
        """
        filepath = self._get_transaction_filepath(transaction_id)
        
        # Read current state with locking
        transaction_data = self._read_json_with_lock(filepath)
        if not transaction_data:
            return False
        
        # Check if instance exists
        if sop_instance_uid not in transaction_data["instances"]:
            return False
        
        # Get old status for summary update
        old_status = transaction_data["instances"][sop_instance_uid]["status"]
        
        # Update instance
        now = datetime.utcnow().isoformat() + 'Z'
        transaction_data["instances"][sop_instance_uid]["status"] = status
        transaction_data["instances"][sop_instance_uid]["updated_at"] = now
        
        if checksum:
            transaction_data["instances"][sop_instance_uid]["checksum"] = checksum
        
        if error_message:
            transaction_data["instances"][sop_instance_uid]["error_message"] = error_message
        
        if status == "failed":
            transaction_data["instances"][sop_instance_uid]["retry_count"] += 1
        
        if status == "completed":
            transaction_data["instances"][sop_instance_uid]["completed_at"] = now
        
        if status == "failed":
            transaction_data["instances"][sop_instance_uid]["last_attempt_at"] = now
        
        # Update summary counts
        summary = transaction_data["summary"]
        
        # Decrement old status count
        if old_status in summary:
            summary[old_status] = max(0, summary.get(old_status, 0) - 1)
        
        # Increment new status count
        if status not in summary:
            summary[status] = 0
        summary[status] += 1
        
        # Update transaction timestamp
        transaction_data["updated_at"] = now
        
        # Check if all instances are completed
        if summary.get("completed", 0) == transaction_data["expected_instances"]:
            transaction_data["status"] = "completed"
        elif summary.get("failed", 0) > 0:
            transaction_data["status"] = "partial"
        
        # Write updated state atomically
        try:
            self._atomic_write_json(filepath, transaction_data)
            
            # Write log entry
            log_entry = {
                "event": f"instance_{status}",
                "timestamp": now,
                "sop_uid": sop_instance_uid
            }
            if checksum:
                log_entry["checksum"] = checksum
            if error_message:
                log_entry["error"] = error_message
            
            self._append_to_transaction_log(transaction_id, log_entry)
            
            # If failed, also append to global failed instances log
            if status == "failed":
                self._append_to_failed_instances_log(
                    transaction_id,
                    sop_instance_uid,
                    transaction_data["instances"][sop_instance_uid]["retry_count"],
                    error_message
                )
            
            return True
        except Exception as e:
            print(f"Error updating instance {sop_instance_uid} in transaction {transaction_id}: {e}")
            return False
    
    def get_transaction_status(self, transaction_id: str) -> Optional[Dict[str, Any]]:
        """Get the current status of a transaction.
        
        Args:
            transaction_id: Transaction identifier
            
        Returns:
            Dictionary containing transaction state, or None if not found
        """
        filepath = self._get_transaction_filepath(transaction_id)
        return self._read_json_with_lock(filepath)
    
    def get_pending_instances(self, transaction_id: str) -> List[str]:
        """Get list of pending SOP Instance UIDs for a transaction.
        
        Args:
            transaction_id: Transaction identifier
            
        Returns:
            List of SOP Instance UIDs with status 'pending'
        """
        transaction_data = self.get_transaction_status(transaction_id)
        if not transaction_data:
            return []
        
        pending = []
        for sop_uid, instance_data in transaction_data["instances"].items():
            if instance_data["status"] == "pending":
                pending.append(sop_uid)
        
        return pending
    
    def get_failed_instances(self, transaction_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Get failed instances, optionally filtered by transaction.
        
        Args:
            transaction_id: Optional transaction identifier to filter by
            
        Returns:
            List of dictionaries containing failed instance information
        """
        if transaction_id:
            # Get failed instances from specific transaction
            transaction_data = self.get_transaction_status(transaction_id)
            if not transaction_data:
                return []
            
            failed = []
            for sop_uid, instance_data in transaction_data["instances"].items():
                if instance_data["status"] == "failed":
                    failed.append({
                        "transaction_id": transaction_id,
                        "sop_instance_uid": sop_uid,
                        "retry_count": instance_data["retry_count"],
                        "error_message": instance_data.get("error_message"),
                        "last_attempt_at": instance_data.get("last_attempt_at")
                    })
            return failed
        else:
            # Parse global failed instances log
            if not self.failed_instances_log.exists():
                return []
            
            failed = []
            try:
                with open(self.failed_instances_log, 'r', encoding='utf-8') as f:
                    for line in f:
                        try:
                            entry = json.loads(line.strip())
                            failed.append(entry)
                        except json.JSONDecodeError:
                            continue
            except IOError:
                pass
            
            return failed
    
    def mark_transaction_complete(self, transaction_id: str) -> bool:
        """Mark a transaction as completed.
        
        Args:
            transaction_id: Transaction identifier
            
        Returns:
            True if marked successfully, False otherwise
        """
        filepath = self._get_transaction_filepath(transaction_id)
        
        transaction_data = self._read_json_with_lock(filepath)
        if not transaction_data:
            return False
        
        now = datetime.utcnow().isoformat() + 'Z'
        transaction_data["status"] = "completed"
        transaction_data["updated_at"] = now
        transaction_data["completed_at"] = now
        
        try:
            self._atomic_write_json(filepath, transaction_data)
            
            self._append_to_transaction_log(
                transaction_id,
                {"event": "transaction_completed", "timestamp": now}
            )
            
            return True
        except Exception as e:
            print(f"Error marking transaction {transaction_id} as complete: {e}")
            return False
    
    def list_all_transactions(self) -> List[Dict[str, Any]]:
        """List all transactions with summary information.
        
        Returns:
            List of dictionaries containing transaction summaries
        """
        transactions = []
        
        # List all JSON files in state directory
        for filepath in self.state_dir.glob("*.json"):
            transaction_data = self._read_json_with_lock(filepath)
            if transaction_data:
                # Extract summary information
                transactions.append({
                    "transaction_id": transaction_data["transaction_id"],
                    "status": transaction_data["status"],
                    "study_uid": transaction_data["study_uid"],
                    "series_uid": transaction_data["series_uid"],
                    "patient_id": transaction_data["patient_id"],
                    "expected_instances": transaction_data["expected_instances"],
                    "summary": transaction_data["summary"],
                    "created_at": transaction_data["created_at"],
                    "updated_at": transaction_data["updated_at"]
                })
        
        # Sort by creation time (newest first)
        transactions.sort(key=lambda x: x["created_at"], reverse=True)
        
        return transactions
    
    def archive_completed_transaction(self, transaction_id: str) -> bool:
        """Move a completed transaction to the archived directory.
        
        Args:
            transaction_id: Transaction identifier
            
        Returns:
            True if archived successfully, False otherwise
        """
        filepath = self._get_transaction_filepath(transaction_id)
        log_filepath = self._get_transaction_log_filepath(transaction_id)
        
        if not filepath.exists():
            return False
        
        # Check if transaction is completed
        transaction_data = self._read_json_with_lock(filepath)
        if not transaction_data or transaction_data["status"] != "completed":
            return False
        
        try:
            # Move transaction file to completed directory
            archived_filepath = self.completed_dir / filepath.name
            os.replace(filepath, archived_filepath)
            
            # Move log file if it exists
            if log_filepath.exists():
                archived_log_filepath = self.completed_dir / log_filepath.name
                os.replace(log_filepath, archived_log_filepath)
            
            return True
        except Exception as e:
            print(f"Error archiving transaction {transaction_id}: {e}")
            return False
    
    def _append_to_transaction_log(self, transaction_id: str, log_entry: Dict[str, Any]):
        """Append a log entry to the transaction-specific log file.
        
        Args:
            transaction_id: Transaction identifier
            log_entry: Dictionary containing log entry data
        """
        log_filepath = self._get_transaction_log_filepath(transaction_id)
        
        try:
            with open(log_filepath, 'a', encoding='utf-8') as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + '\n')
        except IOError as e:
            print(f"Error writing to transaction log {transaction_id}: {e}")
    
    def _append_to_failed_instances_log(
        self,
        transaction_id: str,
        sop_instance_uid: str,
        retry_count: int,
        error_message: Optional[str]
    ):
        """Append a failed instance entry to the global failed instances log.
        
        Args:
            transaction_id: Transaction identifier
            sop_instance_uid: SOP Instance UID that failed
            retry_count: Number of retry attempts
            error_message: Error message
        """
        now = datetime.utcnow().isoformat() + 'Z'
        
        entry = {
            "timestamp": now,
            "transaction_id": transaction_id,
            "sop_uid": sop_instance_uid,
            "retry_count": retry_count,
            "error": error_message
        }
        
        try:
            with open(self.failed_instances_log, 'a', encoding='utf-8') as f:
                f.write(json.dumps(entry, ensure_ascii=False) + '\n')
        except IOError as e:
            print(f"Error writing to failed instances log: {e}")
