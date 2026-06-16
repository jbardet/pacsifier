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

"""Test utility for testing transaction tracking with local DICOM files (without PACS server)."""

import os
import sys
import argparse
from pathlib import Path
from typing import Dict, List, Optional
from collections import defaultdict
import time

try:
    from pydicom import dcmread, Dataset
    from pydicom.errors import InvalidDicomError
except ImportError:
    print("Error: pydicom is required. Install with: pip install pydicom")
    sys.exit(1)

from pacsifier.core.transaction_state import TransactionStateManager
from pacsifier.core.retry_manager import RetryManager, RetryPolicy
from pacsifier.core.verification import verify_transaction_complete, generate_transaction_report
from pacsifier.core.checksum import calculate_dicom_checksum
from pacsifier.core.logger import setup_logging, get_logger


def scan_dicom_directory(directory: str, recursive: bool = True) -> Dict[str, Dict[str, List[str]]]:
    """Scan directory for DICOM files and organize by Study/Series.
    
    Args:
        directory: Directory path to scan
        recursive: Whether to scan subdirectories
        
    Returns:
        Dictionary structure:
        {
            study_uid: {
                series_uid: [list of file paths]
            }
        }
    """
    dicom_files = defaultdict(lambda: defaultdict(list))
    
    path = Path(directory)
    if not path.exists():
        raise ValueError(f"Directory does not exist: {directory}")
    
    # Find all DICOM files
    pattern = "**/*" if recursive else "*"
    for file_path in path.glob(pattern):
        if not file_path.is_file():
            continue
        
        # Try to read as DICOM
        try:
            dataset = dcmread(str(file_path), stop_before_pixels=False)
            
            # Extract UIDs
            study_uid = dataset.get('StudyInstanceUID', '')
            series_uid = dataset.get('SeriesInstanceUID', '')
            sop_uid = dataset.get('SOPInstanceUID', '')
            
            if study_uid and series_uid and sop_uid:
                dicom_files[study_uid][series_uid].append(str(file_path))
            else:
                print(f"Warning: Missing UIDs in {file_path}")
                
        except InvalidDicomError:
            # Not a DICOM file, skip
            continue
        except Exception as e:
            print(f"Error reading {file_path}: {e}")
            continue
    
    return dicom_files


def get_sop_instance_uids_from_files(file_paths: List[str]) -> List[str]:
    """Extract SOP Instance UIDs from DICOM files.
    
    Args:
        file_paths: List of DICOM file paths
        
    Returns:
        List of SOP Instance UIDs
    """
    sop_uids = []
    
    for file_path in file_paths:
        try:
            dataset = dcmread(str(file_path), stop_before_pixels=False)
            sop_uid = dataset.get('SOPInstanceUID', '')
            if sop_uid:
                sop_uids.append(sop_uid)
        except Exception as e:
            print(f"Error reading {file_path}: {e}")
            continue
    
    return sop_uids


def simulate_send_to_karnak(
    file_path: str,
    transaction_state_manager: TransactionStateManager,
    transaction_id: str,
    sop_instance_uid: str,
    karnak_address: Optional[str] = None,
    simulate: bool = True
) -> bool:
    """Simulate sending a DICOM file to Karnak (or actually send if simulate=False).
    
    Args:
        file_path: Path to DICOM file
        transaction_state_manager: Transaction state manager
        transaction_id: Transaction ID
        sop_instance_uid: SOP Instance UID
        karnak_address: Optional Karnak address (if not simulating)
        simulate: If True, simulate the transfer; if False, actually send via movescu
        
    Returns:
        True if successful, False otherwise
    """
    logger = get_logger("test_local")
    
    # Update status to in_progress
    transaction_state_manager.update_instance_status(
        transaction_id,
        sop_instance_uid,
        "in_progress"
    )
    
    if simulate:
        # Simulate transfer delay
        time.sleep(0.1)
        
        # Simulate success (you can modify this to simulate failures)
        # For testing failures, you could randomly fail some instances:
        # import random
        # if random.random() < 0.1:  # 10% failure rate
        #     transaction_state_manager.update_instance_status(
        #         transaction_id, sop_instance_uid, "failed", error_message="Simulated failure"
        #     )
        #     return False
        
        # Read DICOM and calculate checksum
        try:
            dataset = dcmread(file_path, stop_before_pixels=False)
            checksum = calculate_dicom_checksum(dataset)
            
            # Simulate successful transfer
            transaction_state_manager.update_instance_status(
                transaction_id,
                sop_instance_uid,
                "completed",
                checksum=checksum
            )
            
            logger.debug("Simulated transfer successful for %s", sop_instance_uid)
            return True
            
        except Exception as e:
            transaction_state_manager.update_instance_status(
                transaction_id,
                sop_instance_uid,
                "failed",
                error_message=f"Error reading file: {str(e)}"
            )
            return False
    
    else:
        # Actually send via movescu (requires Karnak to be running)
        from pacsifier.core.dcmtk.commands import send_to_karnak
        
        # Extract metadata from file
        dataset = dcmread(file_path, stop_before_pixels=False)
        patient_id = dataset.get('PatientID', '')
        study_uid = dataset.get('StudyInstanceUID', '')
        series_uid = dataset.get('SeriesInstanceUID', '')
        study_date = dataset.get('StudyDate', '')
        
        try:
            result = send_to_karnak(
                study_date=study_date,
                patient_id=patient_id,
                study_instance_uid=study_uid,
                series_instance_uid=series_uid,
                sop_instance_uid=sop_instance_uid,
                karnak_address=karnak_address or "localhost",
                karnak_port=11112,
                karnak_aet="KARNAK",
                pynetdicom_port=11113,
                pynetdicom_aet="RECEIVER",
                transaction_state_manager=transaction_state_manager,
                transaction_id=transaction_id
            )
            
            # Status already updated by send_to_karnak
            return True
            
        except Exception as e:
            transaction_state_manager.update_instance_status(
                transaction_id,
                sop_instance_uid,
                "failed",
                error_message=f"Transfer error: {str(e)}"
            )
            return False


def process_local_dicoms(
    input_directory: str,
    output_directory: str,
    transaction_state_dir: Optional[str] = None,
    simulate: bool = True,
    karnak_address: Optional[str] = None,
    instance_delay: float = 0.5,
    auto_retry: bool = True,
    logger=None
) -> Dict[str, Dict]:
    """Process local DICOM files through transaction tracking system.
    
    Args:
        input_directory: Directory containing local DICOM files
        output_directory: Output directory for results
        transaction_state_dir: Directory for transaction state files
        simulate: If True, simulate transfers; if False, actually send to Karnak
        karnak_address: Karnak address (if not simulating)
        instance_delay: Delay between instances in seconds
        auto_retry: Whether to auto-retry failed instances
        logger: Optional logger instance
        
    Returns:
        Dictionary with processing results
    """
    if logger is None:
        logger = get_logger("test_local")
    
    logger.info("Scanning DICOM files in: %s", input_directory)
    
    # Scan directory for DICOM files
    dicom_files = scan_dicom_directory(input_directory, recursive=True)
    
    if not dicom_files:
        logger.error("No DICOM files found in %s", input_directory)
        return {}
    
    logger.info("Found %d study(ies) with DICOM files", len(dicom_files))
    
    # Initialize transaction state manager
    if transaction_state_dir is None:
        transaction_state_dir = os.path.join(output_directory, "transactions")
    
    transaction_state_manager = TransactionStateManager(transaction_state_dir)
    logger.info("Transaction state directory: %s", transaction_state_dir)
    
    results = {}
    
    # Process each study/series
    for study_uid, series_dict in dicom_files.items():
        for series_uid, file_paths in series_dict.items():
            logger.info(
                "Processing series %s (%d files)",
                series_uid[:16] + "...",
                len(file_paths)
            )
            
            # Get SOP Instance UIDs from files
            sop_instance_uids = get_sop_instance_uids_from_files(file_paths)
            
            if not sop_instance_uids:
                logger.warning("No valid SOP Instance UIDs found for series %s", series_uid)
                continue
            
            # Read first file to get metadata
            try:
                first_dataset = dcmread(file_paths[0], stop_before_pixels=False)
                patient_id = first_dataset.get('PatientID', 'UNKNOWN')
            except Exception as e:
                logger.error("Error reading first file: %s", e)
                patient_id = "UNKNOWN"
            
            # Create transaction
            transaction_id = transaction_state_manager.generate_transaction_id(
                study_uid,
                series_uid
            )
            
            transaction_state_manager.create_transaction(
                transaction_id=transaction_id,
                study_uid=study_uid,
                series_uid=series_uid,
                patient_id=patient_id,
                sop_instance_uids=sop_instance_uids
            )
            
            logger.info("Created transaction %s for %d instances", transaction_id, len(sop_instance_uids))
            
            # Create mapping from SOP UID to file path
            sop_to_file = {}
            for file_path in file_paths:
                try:
                    dataset = dcmread(file_path, stop_before_pixels=False)
                    sop_uid = dataset.get('SOPInstanceUID', '')
                    if sop_uid:
                        sop_to_file[sop_uid] = file_path
                except Exception:
                    continue
            
            # Process each instance
            for sop_uid in sop_instance_uids:
                file_path = sop_to_file.get(sop_uid)
                if not file_path:
                    logger.warning("File not found for SOP UID %s", sop_uid)
                    transaction_state_manager.update_instance_status(
                        transaction_id,
                        sop_uid,
                        "failed",
                        error_message="File not found"
                    )
                    continue
                
                # Send to Karnak (or simulate)
                simulate_send_to_karnak(
                    file_path,
                    transaction_state_manager,
                    transaction_id,
                    sop_uid,
                    karnak_address=karnak_address,
                    simulate=simulate
                )
                
                # Delay between instances
                time.sleep(instance_delay)
            
            # Verify transaction completeness
            if verify_transaction_complete(transaction_state_manager, transaction_id):
                logger.info("Transaction %s completed successfully", transaction_id)
                transaction_state_manager.mark_transaction_complete(transaction_id)
            else:
                logger.warning("Transaction %s incomplete", transaction_id)
                
                # Auto-retry if enabled
                if auto_retry:
                    logger.info("Auto-retrying failed instances for transaction %s", transaction_id)
                    
                    retry_policy = RetryPolicy(
                        max_attempts=3,
                        base_delay=5.0
                    )
                    
                    retry_manager = RetryManager(transaction_state_manager, retry_policy, logger)
                    
                    # Prepare transfer kwargs for retry
                    transfer_kwargs = {
                        'file_path': None,  # Will be set per instance
                        'karnak_address': karnak_address,
                        'simulate': simulate
                    }
                    
                    # Retry failed instances
                    failed_instances = transaction_state_manager.get_failed_instances(transaction_id)
                    for failed in failed_instances:
                        sop_uid = failed['sop_instance_uid']
                        file_path = sop_to_file.get(sop_uid)
                        if file_path:
                            transfer_kwargs['file_path'] = file_path
                            simulate_send_to_karnak(
                                file_path,
                                transaction_state_manager,
                                transaction_id,
                                sop_uid,
                                karnak_address=karnak_address,
                                simulate=simulate
                            )
            
            # Generate final report
            report = generate_transaction_report(transaction_state_manager, transaction_id, logger)
            logger.info(
                "Transaction %s: %d/%d instances completed (%.1f%%)",
                transaction_id,
                report['counts']['completed'],
                report['counts']['expected'],
                report['metrics']['completion_rate']
            )
            
            results[transaction_id] = report
    
    return results


def main():
    """Main entry point for test utility."""
    parser = argparse.ArgumentParser(
        description="Test transaction tracking with local DICOM files (no PACS required)"
    )
    
    parser.add_argument(
        'input_directory',
        help='Directory containing local DICOM files'
    )
    
    parser.add_argument(
        '--output-directory',
        default='./test_output',
        help='Output directory for transaction state files (default: ./test_output)'
    )
    
    parser.add_argument(
        '--transaction-state-dir',
        help='Transaction state directory (default: <output_directory>/transactions)'
    )
    
    parser.add_argument(
        '--simulate',
        action='store_true',
        default=True,
        help='Simulate transfers (default: True)'
    )
    
    parser.add_argument(
        '--no-simulate',
        dest='simulate',
        action='store_false',
        help='Actually send to Karnak (requires Karnak running)'
    )
    
    parser.add_argument(
        '--karnak-address',
        help='Karnak server address (required if --no-simulate)'
    )
    
    parser.add_argument(
        '--instance-delay',
        type=float,
        default=0.5,
        help='Delay between instances in seconds (default: 0.5)'
    )
    
    parser.add_argument(
        '--no-auto-retry',
        dest='auto_retry',
        action='store_false',
        default=True,
        help='Disable automatic retry of failed instances'
    )
    
    parser.add_argument(
        '--log-level',
        default='INFO',
        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
        help='Logging level (default: INFO)'
    )
    
    args = parser.parse_args()
    
    # Setup logging
    setup_logging(level=args.log_level)
    logger = get_logger("test_local")
    
    # Validate arguments
    if not args.simulate and not args.karnak_address:
        logger.error("--karnak-address is required when --no-simulate is used")
        sys.exit(1)
    
    if not os.path.isdir(args.input_directory):
        logger.error("Input directory does not exist: %s", args.input_directory)
        sys.exit(1)
    
    # Create output directory
    os.makedirs(args.output_directory, exist_ok=True)
    
    # Process local DICOM files
    try:
        results = process_local_dicoms(
            input_directory=args.input_directory,
            output_directory=args.output_directory,
            transaction_state_dir=args.transaction_state_dir,
            simulate=args.simulate,
            karnak_address=args.karnak_address,
            instance_delay=args.instance_delay,
            auto_retry=args.auto_retry,
            logger=logger
        )
        
        logger.info("Processing complete. Processed %d transaction(s)", len(results))
        
        # Print summary
        print("\n" + "=" * 80)
        print("Processing Summary")
        print("=" * 80)
        for trans_id, report in results.items():
            print(f"\nTransaction: {trans_id}")
            print(f"  Status: {report['overall_status']}")
            print(f"  Completed: {report['counts']['completed']}/{report['counts']['expected']}")
            print(f"  Completion Rate: {report['metrics']['completion_rate']}%")
            if report['counts']['failed'] > 0:
                print(f"  Failed: {report['counts']['failed']}")
        
        print(f"\nTransaction state files: {args.output_directory}/transactions/")
        print("Use pacsifier-monitor to view detailed status:")
        print(f"  pacsifier-monitor --state-dir {args.output_directory}/transactions list")
        
    except Exception as e:
        logger.error("Error processing DICOM files: %s", e, exc_info=True)
        sys.exit(1)


if __name__ == '__main__':
    main()
