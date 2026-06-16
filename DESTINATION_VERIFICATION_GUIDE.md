# Destination-Aware Verification Guide

## Overview

The transaction tracking system now supports multiple Karnak destinations with destination-specific verification. This ensures that files are verified in the correct location based on which Karnak gateway was used.

## Supported Destinations

### 1. **pynetdicom** (Local Files)
Files are sent back to the local pynetdicom listener and saved to disk. Verification scans the output directory and validates checksums.

**Use case**: When Karnak sends depersonalized files back to pacsifier

### 2. **kheops**
Files are sent to the Kheops PACS system. Verification trusts Karnak's DICOM ACK (API verification to be implemented later).

**Use case**: When Karnak sends depersonalized files to Kheops

### 3. **shanoir**
Files are sent to Shanoir-ng database. Verification trusts Karnak's DICOM ACK (API verification to be implemented later).

**Use case**: When Karnak sends depersonalized files to Shanoir

## Configuration

Add destination parameters to your `config.json`:

```json
{
  "server_address": "your.pacs.server",
  "port": 104,
  ...existing parameters...,
  
  "karnak_address": "192.168.1.20",
  "karnak_port": 11112,
  "karnak_aet": "KARNAK",
  
  "transaction_state_dir": "./data/transactions",
  "karnak_destination": "pynetdicom",
  
  "pynetdicom_address": "0.0.0.0",
  "pynetdicom_port": 11113,
  "pynetdicom_aet": "RECEIVER",
  
  "kheops_api_url": "https://kheops.example.com/api",
  "kheops_api_token": "your-kheops-token",
  
  "shanoir_api_url": "https://shanoir.example.com/api",
  "shanoir_api_token": "your-shanoir-token"
}
```

### Configuration Parameters

| Parameter | Type | Description | Required |
|-----------|------|-------------|----------|
| `karnak_destination` | string | Destination type: `pynetdicom`, `kheops`, or `shanoir` | Yes (default: `pynetdicom`) |
| `kheops_api_url` | string | Kheops API URL | Only if destination=kheops |
| `kheops_api_token` | string | Kheops API token | Only if destination=kheops |
| `shanoir_api_url` | string | Shanoir API URL | Only if destination=shanoir |
| `shanoir_api_token` | string | Shanoir API token | Only if destination=shanoir |

## Usage

### Basic Usage

The destination is specified in the configuration and automatically used during transaction creation:

```python
from pacsifier.core.transaction_state import TransactionStateManager

# Initialize with destination from config
destination = parameters.get('karnak_destination', 'pynetdicom')

# Prepare destination config based on destination type
destination_config = {}
if destination == 'pynetdicom':
    destination_config = {'output_dir': output_directory}
elif destination == 'kheops':
    destination_config = {
        'api_url': parameters.get('kheops_api_url'),
        'api_token': parameters.get('kheops_api_token')
    }
elif destination == 'shanoir':
    destination_config = {
        'api_url': parameters.get('shanoir_api_url'),
        'api_token': parameters.get('shanoir_api_token')
    }

# Create transaction with destination
transaction_state_manager.create_transaction(
    transaction_id=transaction_id,
    study_uid=study_uid,
    series_uid=series_uid,
    patient_id=patient_id,
    sop_instance_uids=sop_uids,
    destination=destination,
    destination_config=destination_config
)
```

### Verification

Verification automatically uses the correct method based on the stored destination:

```python
from pacsifier.core.verification import verify_transaction_complete

# Basic verification (checks transaction state only)
is_complete = verify_transaction_complete(
    transaction_state_manager,
    transaction_id
)

# Full verification (includes destination file check)
is_complete = verify_transaction_complete(
    transaction_state_manager,
    transaction_id,
    verify_destination_files=True
)
```

### Manual Destination Verification

You can also verify specific destinations manually:

```python
from pacsifier.core.destination_verification import verify_destination

# Verify pynetdicom destination
result = verify_destination(
    transaction_state_manager,
    transaction_id,
    destination='pynetdicom',
    destination_config={'output_dir': './output'}
)

print(f"Verified: {result['verified']}/{result['total_expected']}")
print(f"Missing: {result['missing']}")

# Verify Kheops destination
result = verify_destination(
    transaction_state_manager,
    transaction_id,
    destination='kheops',
    destination_config={
        'api_url': 'https://kheops.example.com/api',
        'api_token': 'your-token'
    }
)

# Verify Shanoir destination
result = verify_destination(
    transaction_state_manager,
    transaction_id,
    destination='shanoir',
    destination_config={
        'api_url': 'https://shanoir.example.com/api',
        'api_token': 'your-token'
    }
)
```

## Transaction State Structure

Transactions now include destination information:

```json
{
  "transaction_id": "abc123...",
  "study_uid": "1.2.3.4...",
  "series_uid": "1.2.3.5...",
  "patient_id": "PAT001",
  "expected_instances": 247,
  "status": "in_progress",
  "destination": "pynetdicom",
  "destination_config": {
    "output_dir": "./output"
  },
  "created_at": "2026-01-22T10:30:00Z",
  "updated_at": "2026-01-22T10:32:15Z",
  "instances": {
    ...
  }
}
```

## Verification Behavior by Destination

### pynetdicom (Local Files)

**What it checks:**
- Scans output directory recursively for `.dcm` files
- Matches files by SOPInstanceUID
- Verifies checksums if available
- Reports missing files and checksum mismatches

**Requirements:**
- `output_dir` must be provided in `destination_config`
- pydicom must be installed

**Example result:**
```json
{
  "verified": 245,
  "missing": ["1.2.3.6.2", "1.2.3.6.5"],
  "checksum_mismatches": [],
  "total_expected": 247
}
```

### kheops

**What it checks (currently):**
- Trusts Karnak's DICOM ACK response
- Returns success if transaction state shows completed

**Future implementation:**
- Query Kheops API for study/series
- Verify all SOP Instance UIDs exist in Kheops
- Return actual verification status

**Requirements:**
- None (currently)
- API credentials (for future implementation)

**Example result:**
```json
{
  "verified": 247,
  "missing": [],
  "api_verification": false,
  "total_expected": 247,
  "note": "Verification based on Karnak ACK. API verification not yet implemented."
}
```

### shanoir

**What it checks (currently):**
- Trusts Karnak's DICOM ACK response
- Returns success if transaction state shows completed

**Future implementation:**
- Query Shanoir API for study/series
- Verify all SOP Instance UIDs exist in Shanoir
- Return actual verification status

**Requirements:**
- None (currently)
- API credentials (for future implementation)

**Example result:**
```json
{
  "verified": 247,
  "missing": [],
  "api_verification": false,
  "total_expected": 247,
  "note": "Verification based on Karnak ACK. API verification not yet implemented."
}
```

## Integration with Pacsifier

When using pacsifier with transaction tracking:

```bash
# For pynetdicom destination (local files)
pacsifier --karnak \
  --config config.json \
  --queryfile queries.csv \
  --out_directory ./output \
  --karnak_address 192.168.1.100 \
  --karnak_port 11112 \
  --karnak_aet KARNAK

# Config should have:
# "karnak_destination": "pynetdicom"
```

```bash
# For Kheops destination
# Config should have:
# "karnak_destination": "kheops"
# "kheops_api_url": "https://kheops.example.com/api"
# "kheops_api_token": "your-token"
```

```bash
# For Shanoir destination
# Config should have:
# "karnak_destination": "shanoir"
# "shanoir_api_url": "https://shanoir.example.com/api"
# "shanoir_api_token": "your-token"
```

## Monitoring with Destination Info

The monitor CLI shows destination information:

```bash
# View transaction with destination info
pacsifier-monitor --state-dir ./output/transactions status <transaction_id>
```

Output includes:
```
Transaction Report: abc123def456
================================================================================

Metadata:
  Study UID:     1.2.3.4...
  Series UID:    1.2.3.5...
  Patient ID:    PAT001
  Destination:   pynetdicom
  Created:       2026-01-22T10:30:00Z

Overall Status: COMPLETE

Instance Counts:
  Expected:      247
  Completed:     247
```

## Future Enhancements

### Kheops API Verification

To be implemented:
```python
def verify_kheops_destination(...):
    # Query Kheops API
    response = requests.get(
        f"{kheops_api_url}/studies/{study_uid}/series/{series_uid}",
        headers={"Authorization": f"Bearer {kheops_api_token}"}
    )
    
    # Verify all SOP Instance UIDs exist
    kheops_instances = response.json()['instances']
    ...
```

### Shanoir API Verification

To be implemented:
```python
def verify_shanoir_destination(...):
    # Query Shanoir API
    response = requests.get(
        f"{shanoir_api_url}/examinations",
        headers={"Authorization": f"Bearer {shanoir_api_token}"},
        params={"studyUID": study_uid, "seriesUID": series_uid}
    )
    
    # Verify all SOP Instance UIDs exist
    shanoir_instances = response.json()['instances']
    ...
```

## Troubleshooting

### Issue: "output_dir required for pynetdicom destination"

**Cause**: `destination_config` doesn't include `output_dir` for pynetdicom destination

**Solution**: Ensure configuration includes:
```python
destination_config = {'output_dir': '/path/to/output'}
```

### Issue: "Unknown destination type"

**Cause**: Invalid destination specified

**Solution**: Use only: `pynetdicom`, `kheops`, or `shanoir`

### Issue: Kheops/Shanoir verification always returns True

**Cause**: API verification not yet implemented

**Solution**: This is expected. Currently trusts Karnak's DICOM ACK. API verification will be implemented later.

### Issue: Files verified but checksums don't match

**Cause**: Karnak modified pixel data or metadata during depersonalization

**Solution**:
- Review Karnak depersonalization profile
- Check if modifications are expected
- Consider disabling checksum verification: `enable_checksums: false`

## Best Practices

1. **Always specify destination** in configuration
2. **Use pynetdicom destination** for local testing and debugging
3. **Trust Karnak ACK** for Kheops/Shanoir until API verification is implemented
4. **Monitor transactions** regularly with destination-aware reporting
5. **Document destination** in your workflow documentation

## Summary

- **pynetdicom**: Full file verification with checksum validation
- **kheops**: Trust Karnak ACK (API verification coming soon)
- **shanoir**: Trust Karnak ACK (API verification coming soon)
- Destination stored in transaction state
- Verification automatically uses correct method
- Configuration-driven destination selection
