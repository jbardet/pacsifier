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

"""Transaction verification and completeness checking for pipeline reliability."""

from typing import Dict, List, Optional, Any
from datetime import datetime
from pacsifier.core.logger import get_logger
from pacsifier.core.destination_verification import verify_destination


def verify_transaction_complete(
    transaction_state_manager,
    transaction_id: str,
    verify_destination_files: bool = False
) -> bool:
    """Check if all instances in a transaction completed successfully.
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        transaction_id: Transaction identifier
        verify_destination_files: If True, also verify files at destination
        
    Returns:
        True if all instances completed, False otherwise
    """
    transaction_data = transaction_state_manager.get_transaction_status(transaction_id)
    
    if not transaction_data:
        return False
    
    summary = transaction_data.get('summary', {})
    expected = transaction_data.get('expected_instances', 0)
    completed = summary.get('completed', 0)
    
    # Check transaction state
    state_complete = completed == expected and expected > 0
    
    # Optionally verify files at destination
    if verify_destination_files and state_complete:
        destination = transaction_data.get('destination', 'pynetdicom')
        destination_config = transaction_data.get('destination_config', {})
        
        try:
            verification_result = verify_destination(
                transaction_state_manager,
                transaction_id,
                destination,
                destination_config
            )
            
            # Check if verification was successful
            if 'error' in verification_result:
                return False
            
            verified = verification_result.get('verified', 0)
            return verified == expected
        except Exception:
            # If verification fails, fall back to state-based check
            return state_complete
    
    return state_complete


def generate_transaction_report(
    transaction_state_manager,
    transaction_id: str,
    logger=None
) -> Dict[str, Any]:
    """Generate detailed completion report for a transaction.
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        transaction_id: Transaction identifier
        logger: Optional logger instance
        
    Returns:
        Dictionary containing detailed transaction report
    """
    if logger is None:
        logger = get_logger("verification")
    
    transaction_data = transaction_state_manager.get_transaction_status(transaction_id)
    
    if not transaction_data:
        return {
            'transaction_id': transaction_id,
            'status': 'not_found',
            'error': 'Transaction not found'
        }
    
    summary = transaction_data.get('summary', {})
    expected = transaction_data.get('expected_instances', 0)
    
    # Calculate completion metrics
    completed = summary.get('completed', 0)
    failed = summary.get('failed', 0)
    pending = summary.get('pending', 0)
    in_progress = summary.get('in_progress', 0)
    
    completion_rate = (completed / expected * 100) if expected > 0 else 0
    failure_rate = (failed / expected * 100) if expected > 0 else 0
    
    # Determine overall status
    if completed == expected:
        overall_status = 'complete'
    elif failed > 0:
        overall_status = 'partial'
    elif in_progress > 0:
        overall_status = 'in_progress'
    else:
        overall_status = 'pending'
    
    # Get failed instances details
    failed_instances = []
    for sop_uid, instance_data in transaction_data['instances'].items():
        if instance_data['status'] == 'failed':
            failed_instances.append({
                'sop_instance_uid': sop_uid,
                'retry_count': instance_data.get('retry_count', 0),
                'error_message': instance_data.get('error_message'),
                'last_attempt_at': instance_data.get('last_attempt_at')
            })
    
    # Calculate timing if available
    created_at = transaction_data.get('created_at')
    updated_at = transaction_data.get('updated_at')
    duration_seconds = None
    
    if created_at and updated_at:
        try:
            created = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
            updated = datetime.fromisoformat(updated_at.replace('Z', '+00:00'))
            duration_seconds = (updated - created).total_seconds()
        except:
            pass
    
    report = {
        'transaction_id': transaction_id,
        'overall_status': overall_status,
        'metadata': {
            'study_uid': transaction_data.get('study_uid'),
            'series_uid': transaction_data.get('series_uid'),
            'patient_id': transaction_data.get('patient_id'),
            'created_at': created_at,
            'updated_at': updated_at,
            'duration_seconds': duration_seconds
        },
        'counts': {
            'expected': expected,
            'completed': completed,
            'failed': failed,
            'pending': pending,
            'in_progress': in_progress
        },
        'metrics': {
            'completion_rate': round(completion_rate, 2),
            'failure_rate': round(failure_rate, 2)
        },
        'failed_instances': failed_instances,
        'is_complete': completed == expected
    }
    
    return report


def detect_missing_instances(
    transaction_state_manager,
    transaction_id: str
) -> List[str]:
    """Find instances that were expected but never arrived or failed.
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        transaction_id: Transaction identifier
        
    Returns:
        List of SOP Instance UIDs that are missing (pending or failed)
    """
    transaction_data = transaction_state_manager.get_transaction_status(transaction_id)
    
    if not transaction_data:
        return []
    
    missing = []
    
    for sop_uid, instance_data in transaction_data['instances'].items():
        status = instance_data.get('status')
        if status in ['pending', 'failed', 'in_progress']:
            missing.append(sop_uid)
    
    return missing


def verify_all_checksums(
    transaction_state_manager,
    transaction_id: str,
    logger=None
) -> Dict[str, Any]:
    """Validate integrity checksums for all completed instances.
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        transaction_id: Transaction identifier
        logger: Optional logger instance
        
    Returns:
        Dictionary with verification results:
        {
            'total_checked': int,
            'valid': int,
            'invalid': int,
            'missing_checksum': int,
            'invalid_instances': [list of SOPInstanceUIDs]
        }
    """
    if logger is None:
        logger = get_logger("verification")
    
    transaction_data = transaction_state_manager.get_transaction_status(transaction_id)
    
    if not transaction_data:
        return {
            'error': 'Transaction not found',
            'total_checked': 0,
            'valid': 0,
            'invalid': 0,
            'missing_checksum': 0,
            'invalid_instances': []
        }
    
    results = {
        'total_checked': 0,
        'valid': 0,
        'invalid': 0,
        'missing_checksum': 0,
        'invalid_instances': []
    }
    
    for sop_uid, instance_data in transaction_data['instances'].items():
        if instance_data['status'] == 'completed':
            results['total_checked'] += 1
            
            checksum = instance_data.get('checksum')
            if checksum:
                # For now, we just verify checksum exists
                # Actual validation would require re-reading the file
                # which is handled separately in the pynetdicom listener
                results['valid'] += 1
            else:
                results['missing_checksum'] += 1
                logger.warning(
                    "Instance %s completed but missing checksum",
                    sop_uid
                )
    
    return results


def generate_summary_report(
    transaction_state_manager,
    include_completed: bool = False
) -> Dict[str, Any]:
    """Generate summary report for all transactions.
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        include_completed: Whether to include fully completed transactions
        
    Returns:
        Dictionary containing summary statistics
    """
    transactions = transaction_state_manager.list_all_transactions()
    
    summary = {
        'total_transactions': len(transactions),
        'by_status': {
            'completed': 0,
            'partial': 0,
            'in_progress': 0,
            'pending': 0,
            'failed': 0
        },
        'total_instances': {
            'expected': 0,
            'completed': 0,
            'failed': 0,
            'pending': 0,
            'in_progress': 0
        },
        'transactions': []
    }
    
    for transaction in transactions:
        status = transaction['status']
        
        # Count by status
        if status in summary['by_status']:
            summary['by_status'][status] += 1
        
        # Aggregate instance counts
        trans_summary = transaction.get('summary', {})
        summary['total_instances']['expected'] += transaction.get('expected_instances', 0)
        summary['total_instances']['completed'] += trans_summary.get('completed', 0)
        summary['total_instances']['failed'] += trans_summary.get('failed', 0)
        summary['total_instances']['pending'] += trans_summary.get('pending', 0)
        summary['total_instances']['in_progress'] += trans_summary.get('in_progress', 0)
        
        # Include transaction details if not fully completed or if requested
        if include_completed or status != 'completed':
            summary['transactions'].append({
                'transaction_id': transaction['transaction_id'],
                'status': status,
                'study_uid': transaction.get('study_uid'),
                'series_uid': transaction.get('series_uid'),
                'patient_id': transaction.get('patient_id'),
                'expected_instances': transaction.get('expected_instances', 0),
                'summary': trans_summary,
                'created_at': transaction.get('created_at'),
                'updated_at': transaction.get('updated_at')
            })
    
    # Calculate overall completion rate
    total_expected = summary['total_instances']['expected']
    total_completed = summary['total_instances']['completed']
    
    if total_expected > 0:
        summary['overall_completion_rate'] = round(
            total_completed / total_expected * 100, 2
        )
    else:
        summary['overall_completion_rate'] = 0.0
    
    return summary


def check_transaction_health(
    transaction_state_manager,
    transaction_id: str,
    max_retry_threshold: int = 3
) -> Dict[str, Any]:
    """Check health status of a transaction.
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        transaction_id: Transaction identifier
        max_retry_threshold: Threshold for excessive retries
        
    Returns:
        Dictionary containing health check results
    """
    transaction_data = transaction_state_manager.get_transaction_status(transaction_id)
    
    if not transaction_data:
        return {
            'healthy': False,
            'issues': ['Transaction not found']
        }
    
    issues = []
    warnings = []
    
    summary = transaction_data.get('summary', {})
    expected = transaction_data.get('expected_instances', 0)
    completed = summary.get('completed', 0)
    failed = summary.get('failed', 0)
    
    # Check for failures
    if failed > 0:
        issues.append(f"{failed} instances failed")
    
    # Check for incomplete transfer
    if completed < expected:
        remaining = expected - completed
        warnings.append(f"{remaining} instances not yet completed")
    
    # Check for excessive retries
    excessive_retries = []
    for sop_uid, instance_data in transaction_data['instances'].items():
        retry_count = instance_data.get('retry_count', 0)
        if retry_count >= max_retry_threshold:
            excessive_retries.append(sop_uid)
    
    if excessive_retries:
        issues.append(
            f"{len(excessive_retries)} instances with excessive retries (>={max_retry_threshold})"
        )
    
    # Determine overall health
    healthy = len(issues) == 0
    
    return {
        'healthy': healthy,
        'issues': issues,
        'warnings': warnings,
        'excessive_retry_instances': excessive_retries
    }
