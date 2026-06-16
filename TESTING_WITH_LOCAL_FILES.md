# Testing Transaction Tracking with Local DICOM Files

This guide explains how to test the transaction tracking system using local DICOM files **without needing access to a PACS server**.

## Quick Start

### 1. Prepare Your Local DICOM Files

Organize your DICOM files in a directory (they can be in subdirectories):

```
my_dicom_files/
├── study1/
│   ├── series1/
│   │   ├── instance1.dcm
│   │   ├── instance2.dcm
│   │   └── instance3.dcm
│   └── series2/
│       └── instance1.dcm
└── study2/
    └── series1/
        └── instance1.dcm
```

The tool will automatically:
- Scan all subdirectories recursively
- Extract StudyInstanceUID, SeriesInstanceUID, and SOPInstanceUID from each file
- Group files by study/series
- Create transactions for each series

### 2. Run the Test Utility

#### Simulated Mode (Recommended for Testing)

This mode simulates transfers without actually sending to Karnak:

```bash
# Option 1: Run as Python module
python -m pacsifier.cli.test_local_dicoms \
  /path/to/your/dicom/files \
  --output-directory ./test_output \
  --simulate \
  --instance-delay 0.5

# Option 2: Run directly (if in pacsifier directory)
python pacsifier/cli/test_local_dicoms.py \
  /path/to/your/dicom/files \
  --output-directory ./test_output \
  --simulate \
  --instance-delay 0.5
```

**What it does:**
- Scans your DICOM files
- Creates transaction records
- Simulates sending each instance to Karnak
- Calculates checksums
- Updates transaction state
- Tests retry mechanism (if failures occur)

#### Real Mode (If You Have Karnak Running)

If you have Karnak running locally, you can actually send the files:

```bash
python -m pacsifier.cli.test_local_dicoms \
  /path/to/your/dicom/files \
  --output-directory ./test_output \
  --no-simulate \
  --karnak-address localhost \
  --instance-delay 1.0
```

### 3. Monitor Transactions

After running, check the transaction status:

```bash
# List all transactions
pacsifier-monitor --state-dir ./test_output/transactions list

# Check specific transaction
pacsifier-monitor --state-dir ./test_output/transactions status <transaction_id>

# Show failed instances
pacsifier-monitor --state-dir ./test_output/transactions failed

# Summary report
pacsifier-monitor --state-dir ./test_output/transactions summary
```

## Command-Line Options

```bash
python -m pacsifier.cli.test_local_dicoms [OPTIONS] INPUT_DIRECTORY

Required:
  INPUT_DIRECTORY          Directory containing local DICOM files

Options:
  --output-directory DIR   Output directory for transaction state files
                          (default: ./test_output)

  --transaction-state-dir DIR
                          Transaction state directory
                          (default: <output_directory>/transactions)

  --simulate              Simulate transfers (default: True)
  --no-simulate           Actually send to Karnak (requires Karnak running)

  --karnak-address ADDR  Karnak server address (required if --no-simulate)

  --instance-delay SECONDS
                          Delay between instances in seconds (default: 0.5)

  --no-auto-retry         Disable automatic retry of failed instances

  --log-level LEVEL       Logging level: DEBUG, INFO, WARNING, ERROR
                          (default: INFO)
```

## Example Workflows

### Example 1: Basic Test with Simulation

```bash
# Test with a small set of DICOM files
python -m pacsifier.cli.test_local_dicoms \
  ./sample_dicoms \
  --output-directory ./test_results \
  --simulate \
  --log-level DEBUG
```

### Example 2: Test with Real Karnak

```bash
# Make sure Karnak is running on localhost:11112
python -m pacsifier.cli.test_local_dicoms \
  ./sample_dicoms \
  --output-directory ./test_results \
  --no-simulate \
  --karnak-address localhost \
  --instance-delay 1.0
```

### Example 3: Test Failure Scenarios

To test failure handling, you can modify the `simulate_send_to_karnak()` function in `test_local_dicoms.py` to randomly fail some instances:

```python
# In simulate_send_to_karnak(), add:
import random
if random.random() < 0.1:  # 10% failure rate
    transaction_state_manager.update_instance_status(
        transaction_id, sop_instance_uid, "failed", 
        error_message="Simulated failure"
    )
    return False
```

Then run:
```bash
python -m pacsifier.cli.test_local_dicoms \
  ./sample_dicoms \
  --output-directory ./test_results \
  --simulate \
  --auto-retry
```

This will:
1. Simulate failures for ~10% of instances
2. Automatically retry failed instances
3. Show you the retry mechanism in action

## What Gets Tested

### ✅ Transaction Creation
- Scans local DICOM files
- Extracts metadata (Study/Series/SOP Instance UIDs)
- Creates transaction JSON files
- Initializes all instances as "pending"

### ✅ Instance-Level Tracking
- Processes each DICOM file individually
- Updates status: pending → in_progress → completed/failed
- Calculates checksums for each instance
- Tracks retry counts

### ✅ State Persistence
- Transaction state saved in JSON files
- Atomic file operations
- Crash-safe state management

### ✅ Verification
- Completeness checking
- Missing instance detection
- Completion metrics

### ✅ Retry Mechanism
- Automatic retry of failed instances
- Exponential backoff
- Retry statistics

### ✅ Monitoring
- Transaction status via CLI
- Failed instance tracking
- Completion reports

## Output Structure

After running, you'll have:

```
test_output/
└── transactions/
    ├── abc123def456.json          # Transaction state
    ├── abc123def456.log           # Transaction log
    ├── xyz789ghi012.json          # Another transaction
    ├── xyz789ghi012.log
    └── failed_instances.jsonl     # Global failure log
```

## Troubleshooting

### Issue: "No DICOM files found"

**Cause**: Files might not be valid DICOM or in wrong location

**Solution**:
- Verify files are valid DICOM (try opening with a DICOM viewer)
- Check that files have required tags: StudyInstanceUID, SeriesInstanceUID, SOPInstanceUID
- Ensure input directory path is correct

### Issue: "Missing UIDs in file"

**Cause**: DICOM file is missing required UID tags

**Solution**:
- Verify DICOM files are complete
- Check if files were corrupted
- Some DICOM files might be structured reports (not images) - these are skipped

### Issue: All instances show as "failed"

**Cause**: Error reading DICOM files or checksum calculation failed

**Solution**:
- Check log output for specific errors
- Verify pydicom is installed: `pip install pydicom`
- Try with `--log-level DEBUG` for more details

### Issue: Transaction state files not created

**Cause**: Permission issues or invalid output directory

**Solution**:
- Check write permissions on output directory
- Verify output directory path is valid
- Check disk space

## Testing Different Scenarios

### Scenario 1: Small Series (10-20 instances)

```bash
python -m pacsifier.cli.test_local_dicoms \
  ./small_series \
  --output-directory ./test_small \
  --simulate \
  --instance-delay 0.1
```

**Good for**: Quick testing, verifying basic functionality

### Scenario 2: Large Series (500+ instances)

```bash
python -m pacsifier.cli.test_local_dicoms \
  ./large_series \
  --output-directory ./test_large \
  --simulate \
  --instance-delay 0.2
```

**Good for**: Performance testing, stress testing

### Scenario 3: Multiple Studies/Series

```bash
python -m pacsifier.cli.test_local_dicoms \
  ./multiple_studies \
  --output-directory ./test_multi \
  --simulate
```

**Good for**: Testing transaction isolation, multiple concurrent transactions

### Scenario 4: Failure Testing

Modify code to inject failures, then:

```bash
python -m pacsifier.cli.test_local_dicoms \
  ./sample_dicoms \
  --output-directory ./test_failures \
  --simulate \
  --auto-retry
```

**Good for**: Testing retry mechanism, failure recovery

## Integration with Full Pipeline

Once you've tested with local files, you can:

1. **Verify transaction state files are correct**
   ```bash
   pacsifier-monitor --state-dir ./test_output/transactions list
   ```

2. **Check transaction completeness**
   ```bash
   pacsifier-monitor --state-dir ./test_output/transactions status <transaction_id>
   ```

3. **Export for auditing**
   ```bash
   pacsifier-monitor --state-dir ./test_output/transactions export report.csv
   ```

4. **Test with real PACS** (when available)
   - Use the same transaction tracking system
   - Same monitoring tools
   - Same verification process

## Next Steps

After successful testing with local files:

1. ✅ Verify transaction state files are created correctly
2. ✅ Test failure scenarios and retry mechanism
3. ✅ Verify checksum calculation works
4. ✅ Test monitoring CLI tools
5. ✅ When PACS is available, use same system with real queries

## Tips

- **Start small**: Test with 1-2 series first
- **Use simulation mode**: Faster and doesn't require Karnak
- **Check logs**: Use `--log-level DEBUG` for detailed information
- **Monitor progress**: Use `pacsifier-monitor` in another terminal while processing
- **Test failures**: Modify code to inject failures and test retry mechanism

## Example Output

```
INFO: Scanning DICOM files in: ./sample_dicoms
INFO: Found 2 study(ies) with DICOM files
INFO: Transaction state directory: ./test_output/transactions
INFO: Processing series 1.2.3.4.5... (15 files)
INFO: Created transaction abc123def456 for 15 instances
INFO: Transaction abc123def456 completed successfully
INFO: Transaction abc123def456: 15/15 instances completed (100.0%)
INFO: Processing series 1.2.3.4.6... (23 files)
INFO: Created transaction xyz789ghi012 for 23 instances
INFO: Transaction xyz789ghi012 completed successfully
INFO: Transaction xyz789ghi012: 23/23 instances completed (100.0%)
INFO: Processing complete. Processed 2 transaction(s)

================================================================================
Processing Summary
================================================================================

Transaction: abc123def456
  Status: complete
  Completed: 15/15
  Completion Rate: 100.0%

Transaction: xyz789ghi012
  Status: complete
  Completed: 23/23
  Completion Rate: 100.0%

Transaction state files: ./test_output/transactions/
Use pacsifier-monitor to view detailed status:
  pacsifier-monitor --state-dir ./test_output/transactions list
```

## Support

For issues:
- Check log output with `--log-level DEBUG`
- Verify DICOM files are valid
- Check transaction state files in output directory
- Use `pacsifier-monitor` to inspect transaction details
