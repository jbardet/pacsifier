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

"""Retry management for failed DICOM transfers with exponential backoff."""

import time
from typing import Dict, List, Callable, Any, Optional
from pacsifier.core.logger import get_logger


class RetryPolicy:
    """Configurable retry policy with exponential backoff."""
    
    def __init__(
        self,
        max_attempts: int = 3,
        base_delay: float = 5.0,
        max_delay: float = 300.0,
        exponential_base: float = 2.0
    ):
        """Initialize retry policy.
        
        Args:
            max_attempts: Maximum number of retry attempts
            base_delay: Base delay in seconds before first retry
            max_delay: Maximum delay in seconds (cap for exponential backoff)
            exponential_base: Base for exponential backoff calculation
        """
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.exponential_base = exponential_base
    
    def calculate_backoff(self, retry_count: int) -> float:
        """Calculate backoff delay for a given retry attempt.
        
        Uses exponential backoff: base_delay * (exponential_base ^ retry_count)
        
        Args:
            retry_count: Current retry attempt number (0-indexed)
            
        Returns:
            Delay in seconds, capped at max_delay
        """
        if retry_count <= 0:
            return self.base_delay
        
        delay = self.base_delay * (self.exponential_base ** retry_count)
        return min(delay, self.max_delay)
    
    def should_retry(self, retry_count: int) -> bool:
        """Check if another retry attempt should be made.
        
        Args:
            retry_count: Current retry attempt number
            
        Returns:
            True if retry should be attempted, False otherwise
        """
        return retry_count < self.max_attempts


class RetryManager:
    """Manages retry logic for failed DICOM instance transfers."""
    
    def __init__(
        self,
        transaction_state_manager,
        retry_policy: Optional[RetryPolicy] = None,
        logger=None
    ):
        """Initialize retry manager.
        
        Args:
            transaction_state_manager: TransactionStateManager instance
            retry_policy: Optional RetryPolicy, uses default if not provided
            logger: Optional logger instance
        """
        self.state_manager = transaction_state_manager
        self.retry_policy = retry_policy or RetryPolicy()
        self.logger = logger or get_logger("retry_manager")
    
    def retry_failed_instances(
        self,
        transaction_id: str,
        transfer_function: Callable,
        transfer_kwargs: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Retry all failed instances for a transaction.
        
        Args:
            transaction_id: Transaction identifier
            transfer_function: Function to call for retrying transfer
                              (e.g., send_to_karnak)
            transfer_kwargs: Keyword arguments to pass to transfer function
            
        Returns:
            Dictionary with retry statistics:
            {
                'attempted': int,
                'succeeded': int,
                'failed': int,
                'skipped': int  # Exceeded max retries
            }
        """
        stats = {
            'attempted': 0,
            'succeeded': 0,
            'failed': 0,
            'skipped': 0
        }
        
        # Get failed instances from transaction
        failed_instances = self.state_manager.get_failed_instances(transaction_id)
        
        if not failed_instances:
            self.logger.info("No failed instances found for transaction %s", transaction_id)
            return stats
        
        self.logger.info(
            "Retrying %d failed instances for transaction %s",
            len(failed_instances),
            transaction_id
        )
        
        for instance_info in failed_instances:
            sop_uid = instance_info['sop_instance_uid']
            retry_count = instance_info['retry_count']
            
            # Check if we should retry this instance
            if not self.retry_policy.should_retry(retry_count):
                self.logger.warning(
                    "Instance %s exceeded max retry attempts (%d), skipping",
                    sop_uid,
                    self.retry_policy.max_attempts
                )
                stats['skipped'] += 1
                continue
            
            # Calculate backoff delay
            delay = self.retry_policy.calculate_backoff(retry_count)
            
            self.logger.info(
                "Retrying instance %s (attempt %d/%d) after %.1fs delay",
                sop_uid,
                retry_count + 1,
                self.retry_policy.max_attempts,
                delay
            )
            
            # Wait before retry
            time.sleep(delay)
            
            # Prepare transfer kwargs with SOP UID
            retry_kwargs = transfer_kwargs.copy()
            retry_kwargs['sop_instance_uid'] = sop_uid
            retry_kwargs['transaction_state_manager'] = self.state_manager
            retry_kwargs['transaction_id'] = transaction_id
            
            # Attempt retry
            stats['attempted'] += 1
            
            try:
                # Call transfer function
                transfer_function(**retry_kwargs)
                
                # Check if instance succeeded (state updated by transfer function)
                transaction_data = self.state_manager.get_transaction_status(transaction_id)
                if transaction_data:
                    instance_status = transaction_data['instances'].get(sop_uid, {}).get('status')
                    if instance_status == 'completed':
                        stats['succeeded'] += 1
                        self.logger.info("Instance %s retry succeeded", sop_uid)
                    else:
                        stats['failed'] += 1
                        self.logger.warning("Instance %s retry failed", sop_uid)
                
            except Exception as e:
                stats['failed'] += 1
                self.logger.error(
                    "Exception during retry of instance %s: %s",
                    sop_uid,
                    str(e),
                    exc_info=True
                )
                
                # Update state with error
                self.state_manager.update_instance_status(
                    transaction_id,
                    sop_uid,
                    "failed",
                    error_message=f"Retry exception: {str(e)}"
                )
        
        self.logger.info(
            "Retry complete for transaction %s: %d attempted, %d succeeded, %d failed, %d skipped",
            transaction_id,
            stats['attempted'],
            stats['succeeded'],
            stats['failed'],
            stats['skipped']
        )
        
        return stats
    
    def retry_all_failed_transactions(
        self,
        transfer_function: Callable,
        transfer_kwargs_factory: Callable[[str], Dict[str, Any]]
    ) -> Dict[str, Dict[str, Any]]:
        """Retry failed instances across all transactions.
        
        Args:
            transfer_function: Function to call for retrying transfer
            transfer_kwargs_factory: Function that takes transaction_id and returns
                                    kwargs dict for transfer_function
            
        Returns:
            Dictionary mapping transaction_id to retry statistics
        """
        all_stats = {}
        
        # Get all transactions
        transactions = self.state_manager.list_all_transactions()
        
        # Filter to transactions with failures
        failed_transactions = [
            t for t in transactions
            if t['summary'].get('failed', 0) > 0
        ]
        
        if not failed_transactions:
            self.logger.info("No transactions with failed instances found")
            return all_stats
        
        self.logger.info(
            "Found %d transactions with failed instances",
            len(failed_transactions)
        )
        
        for transaction in failed_transactions:
            transaction_id = transaction['transaction_id']
            
            self.logger.info(
                "Processing transaction %s (%d failed instances)",
                transaction_id,
                transaction['summary'].get('failed', 0)
            )
            
            # Get transfer kwargs for this transaction
            try:
                transfer_kwargs = transfer_kwargs_factory(transaction_id)
            except Exception as e:
                self.logger.error(
                    "Failed to get transfer kwargs for transaction %s: %s",
                    transaction_id,
                    str(e)
                )
                continue
            
            # Retry failed instances
            stats = self.retry_failed_instances(
                transaction_id,
                transfer_function,
                transfer_kwargs
            )
            
            all_stats[transaction_id] = stats
        
        return all_stats
    
    def get_retry_candidates(
        self,
        transaction_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Get list of instances that are candidates for retry.
        
        Args:
            transaction_id: Optional transaction ID to filter by
            
        Returns:
            List of dictionaries containing instance info and retry eligibility
        """
        candidates = []
        
        # Get failed instances
        failed_instances = self.state_manager.get_failed_instances(transaction_id)
        
        for instance_info in failed_instances:
            retry_count = instance_info['retry_count']
            can_retry = self.retry_policy.should_retry(retry_count)
            next_delay = self.retry_policy.calculate_backoff(retry_count) if can_retry else None
            
            candidates.append({
                'transaction_id': instance_info['transaction_id'],
                'sop_instance_uid': instance_info['sop_instance_uid'],
                'retry_count': retry_count,
                'can_retry': can_retry,
                'next_delay': next_delay,
                'error_message': instance_info.get('error_message'),
                'last_attempt_at': instance_info.get('last_attempt_at')
            })
        
        return candidates
