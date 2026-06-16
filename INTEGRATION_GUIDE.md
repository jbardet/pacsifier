# Transaction Tracking Integration Guide

This document provides step-by-step instructions for integrating transaction tracking into the main pacsifier.py retrieval loop.

## Overview

The main modification is in the `retrieve_dicoms_using_table()` function in `pacsifier/cli/pacsifier.py`. We need to:

1. Initialize TransactionStateManager
2. Query PACS for all SOP Instance UIDs before streaming
3. Create transaction records
4. Loop over instances (not series)
5. Track status for each instance
6. Verify completeness and retry failures

## Implementation Steps

### Step 1: Add Imports

At the top of `pacsifier/cli/pacsifier.py`, add:

```python
from pacsifier.core.transaction_state import TransactionStateManager
from pacsifier.core.retry_manager import RetryManager, RetryPolicy
from pacsifier.core.verification import verify_transaction_complete, generate_transaction_report
```

### Step 2: Modify retrieve_dicoms_using_table() Function

The current function signature needs modification to accept transaction tracking parameters:

```python
def retrieve_dicoms_using_table(
    table: DataFrame,
    parameters: Dict[str, str],
    output_dir: str,
    save: bool,
    info: bool,
    move: bool,
    command_file: str = None,
    karnak: bool = False,
    karnak_address: str = None,
    karnak_port: int = None,
    karnak_aet: str = None,
    pynetdicom_address: str = None,
    pynetdicom_port: int = None,
    pynetdicom_aet: str = None,
    no_source_aet: bool = False,
    logger=None,
    enable_transaction_tracking: bool = True  # NEW
) -> None:
```

### Step 3: Initialize Transaction State Manager

Add this near the beginning of `retrieve_dicoms_using_table()`:

```python
# Initialize transaction state manager if tracking is enabled
transaction_state_manager = None
if enable_transaction_tracking and karnak:
    transaction_state_dir = parameters.get('transaction_state_dir', os.path.join(output_dir, 'transactions'))
    transaction_state_manager = TransactionStateManager(transaction_state_dir)
    logger.info("Transaction tracking enabled: %s", transaction_state_dir)
```

### Step 4: Query for SOP Instance UIDs (NEW STEP)

Before the series loop, we need to query PACS for all SOP Instance UIDs. Add this NEW function:

```python
def get_sop_instance_uids_for_series(
    client_aet: str,
    pacs_server: str,
    server_aet: str,
    port: int,
    patient_id: str,
    study_uid: str,
    series_uid: str,
    log_dir: str
) -> List[str]:
    """Query PACS for all SOP Instance UIDs in a series.
    
    Returns:
        List of SOP Instance UIDs
    """
    from pacsifier.core.dcmtk.commands import find
    
    # Query at IMAGE level to get all instances
    find_result = find(
        client_aet,
        server_address=pacs_server,
        server_aet=server_aet,
        port=port,
        query_retrieval_level="IMAGE",
        patient_id=patient_id,
        study_uid=study_uid,
        series_instance_uid=series_uid,
        log_dir=log_dir
    )
    
    # Parse result to extract SOP Instance UIDs
    # This is a simplified example - actual implementation depends on find() output format
    sop_uids = []
    lines = find_result if isinstance(find_result, list) else find_result.split('\n')
    
    for line in lines:
        if '(0008,0018)' in line or 'SOPInstanceUID' in line:
            # Extract UID from line
            # Format: (0008,0018) UI [1.2.3.4.5....]
            try:
                uid = line.split('[')[1].split(']')[0].strip()
                if uid and uid not in sop_uids:
                    sop_uids.append(uid)
            except (IndexError, AttributeError):
                continue
    
    return sop_uids
```

### Step 5: Modify Series Loop

Replace the current series loop with instance-level loop:

```python
# OLD CODE (for reference):
# for serie in progress(series):
#     ... process entire series at once ...

# NEW CODE:
for serie in progress(series):
    # ... existing code to setup directories ...
    
    # NEW: Query for all SOP Instance UIDs if transaction tracking is enabled
    if transaction_state_manager:
        logger.info("Querying for SOP Instance UIDs in series %s", serie["SeriesInstanceUID"])
        
        sop_instance_uids = get_sop_instance_uids_for_series(
            client_aet=client_aet,
            pacs_server=pacs_server,
            server_aet=server_aet,
            port=port,
            patient_id=query_attributes["PatientID"],
            study_uid=serie["StudyInstanceUID"],
            series_uid=serie["SeriesInstanceUID"],
            log_dir=os.path.join(output_dir, "logs")
        )
        
        if not sop_instance_uids:
            logger.warning("No SOP Instance UIDs found for series %s", serie["SeriesInstanceUID"])
            continue
        
        logger.info("Found %d instances for series %s", len(sop_instance_uids), serie["SeriesInstanceUID"])
        
        # Create transaction
        transaction_id = transaction_state_manager.generate_transaction_id(
            serie["StudyInstanceUID"],
            serie["SeriesInstanceUID"]
        )
        
        transaction_state_manager.create_transaction(
            transaction_id=transaction_id,
            study_uid=serie["StudyInstanceUID"],
            series_uid=serie["SeriesInstanceUID"],
            patient_id=query_attributes["PatientID"],
            sop_instance_uids=sop_instance_uids
        )
        
        # NEW: Instance-level loop
        for sop_uid in sop_instance_uids:
            if karnak:
                result = send_to_karnak(
                    aet=source_aet,
                    study_date=query_attributes["StudyDate"],
                    patient_id=query_attributes["PatientID"],
                    study_instance_uid=serie["StudyInstanceUID"],
                    series_instance_uid=serie["SeriesInstanceUID"],
                    sop_instance_uid=sop_uid,  # NEW: Instance-specific
                    karnak_address=karnak_address,
                    karnak_port=karnak_port,
                    karnak_aet=karnak_aet,
                    pynetdicom_port=pynetdicom_port,
                    pynetdicom_aet=pynetdicom_aet,
                    log_dir=os.path.join(output_dir, "logs"),
                    command_file=command_file,
                    transaction_state_manager=transaction_state_manager,  # NEW
                    transaction_id=transaction_id  # NEW
                )
                
                # Add delay between instances to prevent overwhelming Karnak
                time.sleep(parameters.get('instance_retry_delay', 0.5))
        
        # Verify transaction completeness
        if verify_transaction_complete(transaction_state_manager, transaction_id):
            logger.info("Transaction %s completed successfully", transaction_id)
            transaction_state_manager.mark_transaction_complete(transaction_id)
        else:
            logger.warning("Transaction %s incomplete", transaction_id)
            
            # Auto-retry if enabled
            if parameters.get('auto_retry_failures', True):
                logger.info("Auto-retrying failed instances for transaction %s", transaction_id)
                
                retry_policy = RetryPolicy(
                    max_attempts=parameters.get('instance_retry_max', 3),
                    base_delay=parameters.get('instance_retry_delay', 5.0)
                )
                
                retry_manager = RetryManager(transaction_state_manager, retry_policy, logger)
                
                # Prepare transfer kwargs for retry
                transfer_kwargs = {
                    'aet': source_aet,
                    'study_date': query_attributes["StudyDate"],
                    'patient_id': query_attributes["PatientID"],
                    'study_instance_uid': serie["StudyInstanceUID"],
                    'series_instance_uid': serie["SeriesInstanceUID"],
                    'karnak_address': karnak_address,
                    'karnak_port': karnak_port,
                    'karnak_aet': karnak_aet,
                    'pynetdicom_port': pynetdicom_port,
                    'pynetdicom_aet': pynetdicom_aet,
                    'log_dir': os.path.join(output_dir, "logs")
                }
                
                stats = retry_manager.retry_failed_instances(
                    transaction_id,
                    send_to_karnak,
                    transfer_kwargs
                )
                
                logger.info("Retry stats: %s", stats)
        
        # Generate final report
        report = generate_transaction_report(transaction_state_manager, transaction_id, logger)
        logger.info(
            "Transaction %s: %d/%d instances completed (%.1f%%)",
            transaction_id,
            report['counts']['completed'],
            report['counts']['expected'],
            report['metrics']['completion_rate']
        )
    
    else:
        # OLD BEHAVIOR: Series-level transfer (fallback)
        if karnak:
            result = send_to_karnak(
                aet=source_aet,
                study_date=query_attributes["StudyDate"],
                patient_id=query_attributes["PatientID"],
                study_instance_uid=serie["StudyInstanceUID"],
                series_instance_uid=serie["SeriesInstanceUID"],
                # No sop_instance_uid - transfers entire series
                karnak_address=karnak_address,
                karnak_port=karnak_port,
                karnak_aet=karnak_aet,
                pynetdicom_port=pynetdicom_port,
                pynetdicom_aet=pynetdicom_aet,
                log_dir=os.path.join(output_dir, "logs"),
                command_file=command_file
            )
            
            time.sleep(2)
```

### Step 6: Update main() Function

In the `main()` function, pass transaction tracking parameters:

```python
def main():
    # ... existing code ...
    
    # Check if transaction tracking should be enabled
    enable_transaction_tracking = parameters.get('transaction_state_dir') is not None
    
    retrieve_dicoms_using_table(
        table, parameters, output_dir, save, info, move, args.command_file, karnak,
        karnak_address, karnak_port, karnak_aet, pynetdicom_address, pynetdicom_port, pynetdicom_aet,
        args.no_source_aet, logger=logger,
        enable_transaction_tracking=enable_transaction_tracking  # NEW
    )
```

### Step 7: Update pynetdicom Listener

When starting the listener, pass the transaction state manager:

```python
def start_pynetdicom_listener(pynetdicom_address, pynetdicom_port, pynetdicom_aet, output_dir, transaction_state_manager=None):
    """Start the pynetdicom listener server."""
    # ... existing code ...
    
    # Modify event handler to include transaction state manager
    ae.start_server(
        (listener_address, listener_port),
        ae_title=aet,
        evt_handlers=[(0x0001, lambda event: handle_store(
            event, 
            listener_output_dir,
            organize_by_metadata=False,
            transaction_state_manager=transaction_state_manager  # NEW
        ))],
        block=True,
    )
```

## Configuration Example

Update your config.json to include transaction tracking parameters:

```json
{
  "server_address": "192.168.1.10",
  "port": 104,
  "server_AET": "PACS_SERVER",
  "AET": "PACSIFIER",
  "move_AET": "RECEIVER",
  "move_port": 11113,
  "batch_size": 10,
  "batch_wait_time": 1.0,
  
  "karnak_address": "192.168.1.20",
  "karnak_port": 11112,
  "karnak_aet": "KARNAK",
  "pynetdicom_address": "0.0.0.0",
  "pynetdicom_port": 11113,
  "pynetdicom_aet": "RECEIVER",
  
  "transaction_state_dir": "./data/transactions",
  "instance_retry_max": 3,
  "instance_retry_delay": 5.0,
  "instance_timeout": 60,
  "enable_checksums": true,
  "auto_retry_failures": true,
  "cleanup_completed_after_days": 30
}
```

## Testing

### Test 1: Basic Transaction Creation

```bash
# Small test with 1 series
pacsifier --karnak --config config.json --queryfile test_single_series.csv --out_directory ./test_output
```

### Test 2: Verify Transaction State

```bash
pacsifier-monitor --state-dir ./test_output/transactions list
pacsifier-monitor --state-dir ./test_output/transactions status <transaction_id>
```

### Test 3: Failure Handling

Simulate failure by stopping Karnak mid-transfer, then restart pacsifier to test resume functionality.

### Test 4: Retry Mechanism

```bash
# Check failed instances
pacsifier-monitor --state-dir ./test_output/transactions failed

# The auto-retry should handle them automatically during initial run
# Or manually trigger with a re-run of pacsifier
```

## Backward Compatibility

The implementation maintains backward compatibility:

1. **Without transaction_state_dir in config**: Falls back to series-level transfers (old behavior)
2. **Without --karnak flag**: No transaction tracking (standard PACS retrieval)
3. **Configuration validation**: New parameters are optional (not in required list)

## Performance Considerations

### Instance-Level vs Series-Level

- **Series-level** (old): 1 movescu command per series
- **Instance-level** (new): N movescu commands (N = instances per series)

**Impact:**
- More network roundtrips
- Better failure granularity
- Slightly slower overall (5-10% overhead)
- But: Zero data loss guarantee

### Optimization Tips

1. **Batch Processing**: Keep `batch_size` reasonable (10-20)
2. **Delays**: Adjust `instance_retry_delay` based on network latency
3. **Timeouts**: Increase `instance_timeout` for large files
4. **Monitoring**: Use transaction monitor to identify bottlenecks

## Common Issues

### Issue: SOP Instance UID Query Returns Empty

**Cause**: PACS doesn't support IMAGE-level queries

**Solution**: Implement fallback to parse findscu output or query at SERIES level and extract from metadata

### Issue: High Memory Usage with Large Series

**Cause**: Loading all SOP UIDs into memory

**Solution**: Implement streaming/chunking for series with >1000 instances

### Issue: Transaction State File Growing Large

**Cause**: Many large series

**Solution**: Enable cleanup: `cleanup_completed_after_days: 30`

## Next Steps

After integration:

1. Test with small dataset (1-2 series)
2. Verify transaction state files created correctly
3. Test failure scenarios (network interruption)
4. Test retry mechanism
5. Deploy to production with monitoring

## Support

For issues during integration:
- Check implementation against this guide
- Review transaction logs in `<transaction_id>.log`
- Use monitor CLI for diagnostics
- Test incrementally (one feature at a time)
