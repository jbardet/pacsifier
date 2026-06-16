#!/usr/bin/env python
"""Example script showing how to test transaction tracking with local DICOM files through Karnak.

This script:
1. Scans local DICOM files
2. Sends them through Karnak (or simulates)
3. Verifies files are received at output directory
4. Uses destination-aware verification for pynetdicom destination
"""

import sys
import os
import time
import threading
from pathlib import Path

# Add parent directory to path to import pacsifier
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from pacsifier.cli.test_local_dicoms import (
    scan_dicom_directory,
    get_sop_instance_uids_from_files
)
from pacsifier.core.transaction_state import TransactionStateManager
from pacsifier.core.retry_manager import RetryManager, RetryPolicy
from pacsifier.core.verification import (
    verify_transaction_complete,
    generate_transaction_report
)
from pacsifier.core.destination_verification import verify_destination
from pacsifier.core.pynetdicom_listener import start_listener
from pacsifier.core.logger import setup_logging, get_logger
from pacsifier.core.dcmtk.commands import run
from pacsifier.core.checksum import calculate_dicom_checksum

try:
    from pydicom import dcmread
except ImportError:
    print("Error: pydicom is required. Install with: pip install pydicom")
    sys.exit(1)


def main():
    """Example usage with Karnak verification."""
    
    # Configuration
    input_directory = r"C:\Users\james\Documents\data\Phantom_Fruits_Nomo\study\se_27slices_noMo_TR500ms_TE12ms_heartPhantom_13"  # Change this to your DICOM directory
    output_directory = r"C:\Users\james\Documents\data\pacsifier_out_test"
    
    # Setup logging (after output_directory is defined)
    log_dir = os.path.join(output_directory, "logs")
    setup_logging(log_dir=log_dir, log_level='INFO', console_output=True)
    logger = get_logger("example")
    simulate = False  # Set to False to actually send through Karnak and verify files at output
    
    # Karnak configuration (when not simulating)
    karnak_address = "localhost"
    karnak_port = 11119  # Port for storescu
    karnak_aet = "KARNAK-GATEWAY"  # Called AET (Karnak's AET)
    local_aet = "INPUT"  # Calling AET (our AET)
    
    # Pynetdicom listener configuration
    pynetdicom_address = "0.0.0.0"
    pynetdicom_port = 11104
    pynetdicom_aet = "LOCAL-STORAGE"
    
    # Destination configuration
    destination = "pynetdicom"
    destination_config = {
        'output_dir': output_directory
    }
    
    if not os.path.exists(input_directory):
        logger.error("Input directory does not exist: %s", input_directory)
        logger.info("Please update 'input_directory' in this script to point to your DICOM files")
        return 1
    
    # Create output directory
    os.makedirs(output_directory, exist_ok=True)
    
    logger.info("=" * 80)
    logger.info("Karnak Local Test with Destination Verification")
    logger.info("=" * 80)
    logger.info("")
    logger.info("This script:")
    logger.info("  1. Scans local DICOM files")
    logger.info("  2. Sends them through Karnak (or simulates)")
    logger.info("  3. Verifies files are received at output directory")
    logger.info("  4. Uses destination-aware verification (pynetdicom)")
    logger.info("")
    logger.info("Configuration:")
    logger.info("  Input directory: %s", input_directory)
    logger.info("  Output directory: %s", output_directory)
    logger.info("  Simulate mode: %s", simulate)
    logger.info("  Destination: %s", destination)
    logger.info("")
    
    if simulate:
        logger.warning("⚠ Running in SIMULATION mode")
        logger.warning("  Files will NOT actually be sent to Karnak")
        logger.warning("  Files will NOT be saved to output directory")
        logger.warning("  Set simulate=False to test with real Karnak")
        logger.info("")
    else:
        logger.info("✓ Running with REAL Karnak")
        logger.info("  Make sure Karnak is running and accessible")
        logger.info("  Pynetdicom listener will be started automatically")
        logger.info("")
    
    # Initialize transaction state manager first (needed for listener)
    transaction_state_dir = os.path.join(output_directory, "transactions")
    transaction_state_manager = TransactionStateManager(transaction_state_dir)
    logger.info("Transaction state directory: %s", transaction_state_dir)
    
    # Start pynetdicom listener if not simulating
    listener_thread = None
    listener_ae = None  # Store AE object for graceful shutdown
    if not simulate:
        logger.info("Starting pynetdicom listener on %s:%s (AET: %s)", 
                   pynetdicom_address, pynetdicom_port, pynetdicom_aet)
        
        def run_listener():
            """Run listener with transaction state manager."""
            nonlocal listener_ae
            try:
                from pynetdicom import AE, evt
                from pynetdicom.sop_class import (
                    CTImageStorage,
                    EnhancedMRImageStorage,
                    EnhancedSRStorage,
                    MRImageStorage,
                    PseudoColorSoftcopyPresentationStageStorage,
                    RTStructureSetStorage,
                    SecondaryCaptureImageStorage,
                    Verification,
                )
                from pacsifier.core.checksum import calculate_dicom_checksum
                
                # Create Application Entity
                ae = AE()
                ae.ae_title = pynetdicom_aet
                listener_ae = ae  # Store for shutdown
                
                # Add supported storage SOP classes (matching the standalone script)
                ae.add_supported_context(Verification)
                ae.add_supported_context(CTImageStorage)
                ae.add_supported_context(MRImageStorage)
                ae.add_supported_context(EnhancedMRImageStorage)
                ae.add_supported_context(EnhancedSRStorage)
                ae.add_supported_context(PseudoColorSoftcopyPresentationStageStorage)
                ae.add_supported_context(SecondaryCaptureImageStorage)
                ae.add_supported_context(RTStructureSetStorage)
                
                # Create handler that includes transaction_state_manager
                def store_handler(event):
                    """Handle incoming C-STORE requests."""
                    try:
                        ds = event.dataset
                        
                        # Validate the dataset
                        if not hasattr(ds, "SOPInstanceUID") or not ds.SOPInstanceUID:
                            logger.error("Invalid DICOM dataset: Missing SOP Instance UID")
                            return 0x0110  # ProcessingFailure
                        
                        sop_instance_uid = ds.SOPInstanceUID
                        
                        # Create output directory if it doesn't exist
                        os.makedirs(output_directory, exist_ok=True)
                        
                        # Generate filename from SOP Instance UID
                        filename = f"{sop_instance_uid}.dcm"
                        file_path = os.path.join(output_directory, filename)
                        
                        # Save the DICOM dataset
                        ds.save_as(file_path)
                        logger.info("Received and saved DICOM file: %s", filename)
                        
                        # Update transaction state if tracking is enabled
                        if transaction_state_manager:
                            try:
                                # Calculate checksum
                                checksum = calculate_dicom_checksum(ds)
                                
                                # Find transaction by SOP Instance UID
                                study_uid = ds.get('StudyInstanceUID', '')
                                series_uid = ds.get('SeriesInstanceUID', '')
                                
                                if study_uid and series_uid:
                                    transaction_id = transaction_state_manager.generate_transaction_id(
                                        study_uid, series_uid
                                    )
                                    
                                    # Check if this transaction exists
                                    transaction_data = transaction_state_manager.get_transaction_status(transaction_id)
                                    
                                    if transaction_data and sop_instance_uid in transaction_data.get('instances', {}):
                                        # Verify checksum if expected checksum exists
                                        expected_checksum = transaction_data['instances'][sop_instance_uid].get('checksum')
                                        
                                        if expected_checksum and expected_checksum != checksum:
                                            logger.warning(
                                                "Checksum mismatch for %s: expected %s, got %s",
                                                sop_instance_uid, expected_checksum, checksum
                                            )
                                        
                                        # Update instance status to completed
                                        transaction_state_manager.update_instance_status(
                                            transaction_id,
                                            sop_instance_uid,
                                            "completed",
                                            checksum=checksum
                                        )
                                        logger.debug("Updated transaction state for %s", sop_instance_uid)
                            except Exception as e:
                                logger.warning("Error updating transaction state: %s", e)
                        
                        return 0x0000  # Success
                    except Exception as e:
                        logger.error("Error saving DICOM file: %s", e, exc_info=True)
                        return 0x0110  # ProcessingFailure
                
                def echo_handler(event):
                    """Handle incoming C-ECHO requests (verification)."""
                    return 0x0000  # Success
                
                # Set up event handlers
                handlers = [
                    (evt.EVT_C_STORE, store_handler),
                    (evt.EVT_C_ECHO, echo_handler),
                ]
                
                # Start the SCP
                listener_address = str(pynetdicom_address) if pynetdicom_address else "0.0.0.0"
                listener_port = int(pynetdicom_port) if pynetdicom_port else 11104
                
                logger.info("Binding listener to %s:%s", listener_address, listener_port)
                try:
                    ae.start_server(
                        (listener_address, listener_port),
                        block=True,
                        evt_handlers=handlers
                    )
                except KeyboardInterrupt:
                    logger.info("Listener received shutdown signal")
                except Exception as server_error:
                    logger.error("Server error: %s", server_error)
                    raise
            except Exception as e:
                logger.error("Listener error: %s", e, exc_info=True)
        
        listener_thread = threading.Thread(target=run_listener, daemon=True)
        listener_thread.start()
        
        # Give listener time to start
        logger.info("Waiting for listener to start...")
        time.sleep(2)
        logger.info("Listener should be running now")
    
    try:
        
        # Scan DICOM files
        logger.info("Scanning DICOM files...")
        dicom_files = scan_dicom_directory(input_directory, recursive=True)
        
        if not dicom_files:
            logger.error("No DICOM files found in %s", input_directory)
            return 1
        
        logger.info("Found %d study(ies) with DICOM files", len(dicom_files))
        
        results = {}
        
        # Process each study/series
        for study_uid, series_dict in dicom_files.items():
            for series_uid, file_paths in series_dict.items():
                logger.info("-" * 80)
                logger.info("Processing series %s (%d files)", 
                           series_uid[:16] + "...", len(file_paths))
                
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
                
                # Create transaction with destination
                transaction_id = transaction_state_manager.generate_transaction_id(
                    study_uid,
                    series_uid
                )
                
                transaction_state_manager.create_transaction(
                    transaction_id=transaction_id,
                    study_uid=study_uid,
                    series_uid=series_uid,
                    patient_id=patient_id,
                    sop_instance_uids=sop_instance_uids,
                    destination=destination,
                    destination_config=destination_config
                )
                
                logger.info("Created transaction %s for %d instances", 
                           transaction_id, len(sop_instance_uids))
                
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
                logger.info("Sending instances to Karnak...")
                
                if simulate:
                    # Simulation mode: just update transaction state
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
                        
                        # Update status to in_progress
                        transaction_state_manager.update_instance_status(
                            transaction_id,
                            sop_uid,
                            "in_progress"
                        )
                        
                        # Simulate transfer delay
                        time.sleep(0.1)
                        
                        # Read DICOM and calculate checksum
                        try:
                            dataset = dcmread(file_path, stop_before_pixels=False)
                            checksum = calculate_dicom_checksum(dataset)
                            
                            # Simulate successful transfer
                            transaction_state_manager.update_instance_status(
                                transaction_id,
                                sop_uid,
                                "completed",
                                checksum=checksum
                            )
                        except Exception as e:
                            transaction_state_manager.update_instance_status(
                                transaction_id,
                                sop_uid,
                                "failed",
                                error_message=f"Error reading file: {str(e)}"
                            )
                else:
                    # Real mode: use storescu to send files to Karnak
                    # Collect all file paths for this series
                    file_paths_to_send = []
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
                        
                        # Update status to in_progress
                        transaction_state_manager.update_instance_status(
                            transaction_id,
                            sop_uid,
                            "in_progress"
                        )
                        file_paths_to_send.append((sop_uid, file_path))
                    
                    if file_paths_to_send:
                        # Build storescu command: storescu -v -aet LOCAL-STORAGE -aec KARNAK-GATEWAY localhost 11119 file1 file2 ...
                        # Convert to absolute paths for storescu
                        file_list = [os.path.abspath(fp) for _, fp in file_paths_to_send]
                        storescu_command = (
                            f"storescu -v "
                            f"-aet {local_aet} "
                            f"-aec {karnak_aet} "
                            f"{karnak_address} {karnak_port} "
                            + " ".join(fp for fp in file_list)
                        )
                        
                        logger.info("Sending %d files to Karnak using storescu...", len(file_paths_to_send))
                        logger.debug("Command: %s", storescu_command)
                        
                        # Execute storescu command
                        log_dir = os.path.join(output_directory, "logs")
                        os.makedirs(log_dir, exist_ok=True)
                        
                        try:
                            result = run(
                                query=storescu_command,
                                log_dir=log_dir,
                                timeout=300  # 5 minute timeout for large batches
                            )
                            
                            # If storescu succeeded, mark all instances as completed
                            # Note: storescu doesn't provide per-file status, so we trust it
                            for sop_uid, file_path in file_paths_to_send:
                                try:
                                    # Calculate checksum for verification
                                    dataset = dcmread(file_path, stop_before_pixels=False)
                                    checksum = calculate_dicom_checksum(dataset)
                                    
                                    transaction_state_manager.update_instance_status(
                                        transaction_id,
                                        sop_uid,
                                        "completed",
                                        checksum=checksum
                                    )
                                except Exception as e:
                                    logger.warning("Error calculating checksum for %s: %s", sop_uid, e)
                                    # Still mark as completed if storescu succeeded
                                    transaction_state_manager.update_instance_status(
                                        transaction_id,
                                        sop_uid,
                                        "completed"
                                    )
                            
                            logger.info("✓ Successfully sent %d files to Karnak", len(file_paths_to_send))
                            
                        except Exception as e:
                            logger.error("✗ Error sending files to Karnak: %s", e)
                            # Mark all as failed
                            for sop_uid, _ in file_paths_to_send:
                                transaction_state_manager.update_instance_status(
                                    transaction_id,
                                    sop_uid,
                                    "failed",
                                    error_message=f"storescu error: {str(e)}"
                                )
                
                # Wait a bit for files to arrive (if not simulating)
                if not simulate:
                    logger.info("Waiting for files to arrive via pynetdicom...")
                    # Wait longer for larger series
                    wait_time = min(10, 2 + len(sop_instance_uids) * 0.1)
                    logger.info("Waiting %d seconds for Karnak to process and send back files...", wait_time)
                    time.sleep(wait_time)
                else:
                    logger.info("Note: In simulation mode, files are not actually saved to output directory.")
                    logger.info("      Set simulate=False and have Karnak running to test full verification.")
                
                # Verify transaction completeness (state-based)
                logger.info("Verifying transaction state...")
                if verify_transaction_complete(transaction_state_manager, transaction_id):
                    logger.info("✓ Transaction state: All instances completed")
                    transaction_state_manager.mark_transaction_complete(transaction_id)
                else:
                    logger.warning("✗ Transaction state: Some instances incomplete")
                
                # Verify files at destination (destination-aware verification)
                logger.info("Verifying files at destination (%s)...", destination)
                verification_result = verify_destination(
                    transaction_state_manager,
                    transaction_id,
                    destination,
                    destination_config
                )
                
                if 'error' in verification_result:
                    logger.error("✗ Destination verification error: %s", verification_result['error'])
                    if simulate:
                        logger.info("  (This is expected in simulation mode - files aren't actually saved)")
                else:
                    verified = verification_result.get('verified', 0)
                    total_expected = verification_result.get('total_expected', 0)
                    missing = verification_result.get('missing', 0)  # Now always an integer count
                    checksum_mismatches = verification_result.get('checksum_mismatches', [])
                    files_found = verification_result.get('files_found', verified)
                    
                    if verified == total_expected:
                        logger.info("✓ Destination verification: All %d/%d files verified at %s", 
                                  verified, total_expected, destination_config.get('output_dir', 'output'))
                    else:
                        logger.warning("✗ Destination verification: %d/%d files verified", 
                                     verified, total_expected)
                        if missing > 0:
                            logger.warning("  Missing files: %d", missing)
                        if checksum_mismatches:
                            logger.warning("  Checksum mismatches: %d", len(checksum_mismatches))
                            if len(checksum_mismatches) <= 5:
                                for mismatch_uid in checksum_mismatches[:5]:
                                    logger.warning("    - %s", mismatch_uid[:32] + "...")
                
                # Generate final report
                report = generate_transaction_report(
                    transaction_state_manager, 
                    transaction_id, 
                    logger
                )
                
                # Add verification results to report
                report['destination_verification'] = verification_result
                
                logger.info(
                    "Transaction %s: %d/%d instances completed (%.1f%%)",
                    transaction_id,
                    report['counts']['completed'],
                    report['counts']['expected'],
                    report['metrics']['completion_rate']
                )
                
                results[transaction_id] = report
        
        # Print summary
        logger.info("")
        logger.info("=" * 80)
        logger.info("Processing Summary")
        logger.info("=" * 80)
        
        for trans_id, report in results.items():
            logger.info("")
            logger.info("Transaction: %s", trans_id)
            logger.info("  Status: %s", report['overall_status'])
            logger.info("  Completed: %d/%d", 
                       report['counts']['completed'], 
                       report['counts']['expected'])
            logger.info("  Completion Rate: %.1f%%", report['metrics']['completion_rate'])
            
            if report['counts']['failed'] > 0:
                logger.info("  Failed: %d", report['counts']['failed'])
            
            # Destination verification summary
            dest_verif = report.get('destination_verification', {})
            if 'error' not in dest_verif:
                verified = dest_verif.get('verified', 0)
                total = dest_verif.get('total_expected', 0)
                logger.info("  Files at destination: %d/%d", verified, total)
                
                missing = dest_verif.get('missing', 0)  # Now always an integer count
                if missing > 0:
                    logger.info("  Missing files: %d", missing)
                if dest_verif.get('checksum_mismatches'):
                    logger.info("  Checksum mismatches: %d", 
                              len(dest_verif['checksum_mismatches']))
        
        logger.info("")
        logger.info("Transaction state files: %s", transaction_state_dir)
        logger.info("Output files: %s", output_directory)
        
        # Count files in output directory
        if os.path.exists(output_directory):
            output_path = Path(output_directory)
            dicom_files = list(output_path.rglob("*.dcm"))
            logger.info("DICOM files found in output: %d", len(dicom_files))
            
            if not simulate and len(dicom_files) == 0:
                logger.warning("⚠ No DICOM files found in output directory!")
                logger.warning("  This might mean:")
                logger.warning("  - Karnak didn't send files back")
                logger.warning("  - Pynetdicom listener didn't receive them")
                logger.warning("  - Files are in a different location")
            elif not simulate:
                logger.info("✓ Files successfully received from Karnak")
        
        logger.info("")
        logger.info("To view detailed status, run:")
        logger.info("  pacsifier-monitor --state-dir %s list", transaction_state_dir)
        
        return 0
        
    except Exception as e:
        logger.error("Error: %s", e, exc_info=True)
        return 1
    finally:
        # Gracefully shutdown the listener
        if listener_ae and not simulate:
            logger.info("Shutting down pynetdicom listener...")
            try:
                # Shutdown the server - this will cause start_server to return
                listener_ae.shutdown()
                logger.info("Listener shutdown signal sent")
            except Exception as e:
                logger.warning("Error shutting down listener: %s", e)
        
        if listener_thread and listener_thread.is_alive():
            logger.info("Waiting for listener thread to finish...")
            # Give it a moment to shut down gracefully
            listener_thread.join(timeout=2)
            if listener_thread.is_alive():
                logger.info("Listener thread still running (will exit with main process as daemon)")


if __name__ == '__main__':
    sys.exit(main())
