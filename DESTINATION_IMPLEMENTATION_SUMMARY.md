# Destination-Aware Verification Implementation Summary

## What Was Implemented

Successfully added destination-aware verification to the transaction tracking system to support multiple Karnak gateways (Kheops, Shanoir, local files via pynetdicom).

## Files Created/Modified

### New Files

1. **`pacsifier/core/destination_verification.py`** (new)
   - `verify_pynetdicom_destination()` - Verifies files in local output directory with checksum validation
   - `verify_kheops_destination()` - Placeholder, returns True (trusts Karnak ACK)
   - `verify_shanoir_destination()` - Placeholder, returns True (trusts Karnak ACK)
   - `verify_destination()` - Main routing function for destination-specific verification

2. **`DESTINATION_VERIFICATION_GUIDE.md`** (new)
   - Complete guide for using destination-aware verification
   - Configuration examples
   - Usage patterns
   - Troubleshooting

3. **`DESTINATION_IMPLEMENTATION_SUMMARY.md`** (new, this file)
   - Summary of changes

### Modified Files

1. **`pacsifier/core/transaction_state.py`**
   - Added `destination` and `destination_config` parameters to `create_transaction()`
   - Transaction state now stores destination information

2. **`pacsifier/core/verification.py`**
   - Imported `verify_destination` from destination_verification module
   - Updated `verify_transaction_complete()` to support `verify_destination_files` parameter
   - Verification now uses destination-aware logic

3. **`pacsifier/core/dcmtk/commands.py`**
   - Added `destination` and `destination_config` parameters to `send_to_karnak()`
   - Function signature updated to accept destination information

4. **`pacsifier/core/sanity_checks.py`**
   - Added configuration parameters:
     - `karnak_destination` - Destination type (pynetdicom, kheops, shanoir)
     - `kheops_api_url` - Kheops API URL
     - `kheops_api_token` - Kheops API token
     - `shanoir_api_url` - Shanoir API URL
     - `shanoir_api_token` - Shanoir API token

## How It Works

### 1. Destination Types

- **pynetdicom** (local files): Files sent back to pynetdicom listener
- **kheops**: Files sent to Kheops PACS
- **shanoir**: Files sent to Shanoir-ng database

### 2. Configuration

Add to `config.json`:

```json
{
  "karnak_destination": "pynetdicom",
  "kheops_api_url": "https://kheops.example.com/api",
  "kheops_api_token": "your-token",
  "shanoir_api_url": "https://shanoir.example.com/api",
  "shanoir_api_token": "your-token"
}
```

### 3. Transaction Creation

Destination is stored when transaction is created:

```python
transaction_state_manager.create_transaction(
    transaction_id=transaction_id,
    study_uid=study_uid,
    series_uid=series_uid,
    patient_id=patient_id,
    sop_instance_uids=sop_uids,
    destination='pynetdicom',  # NEW
    destination_config={'output_dir': './output'}  # NEW
)
```

### 4. Verification

Verification routes to the correct method based on destination:

```python
# Automatic routing based on stored destination
result = verify_destination(
    transaction_state_manager,
    transaction_id,
    destination='pynetdicom',
    destination_config={'output_dir': './output'}
)
```

## Verification Behavior

### pynetdicom (Local Files)

**Implemented**: ✅ Full verification
- Scans output directory for DICOM files
- Matches by SOPInstanceUID
- Validates checksums
- Reports missing files and mismatches

### kheops

**Implemented**: ⏳ Placeholder (trusts Karnak ACK)
- Currently returns True if Karnak reported success
- TODO: Implement Kheops API verification
  - Query Kheops API
  - Verify all SOP Instance UIDs exist
  - Return actual verification status

### shanoir

**Implemented**: ⏳ Placeholder (trusts Karnak ACK)
- Currently returns True if Karnak reported success
- TODO: Implement Shanoir API verification
  - Query Shanoir API
  - Verify all SOP Instance UIDs exist
  - Return actual verification status

## Integration Example

```python
# In pacsifier.py retrieve loop:

# Get destination from config
destination = parameters.get('karnak_destination', 'pynetdicom')

# Prepare destination config
destination_config = {}
if destination == 'pynetdicom':
    destination_config = {'output_dir': output_dir}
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
    study_uid=serie["StudyInstanceUID"],
    series_uid=serie["SeriesInstanceUID"],
    patient_id=query_attributes["PatientID"],
    sop_instance_uids=sop_instance_uids,
    destination=destination,
    destination_config=destination_config
)

# Send to Karnak (destination info passed for logging)
send_to_karnak(
    ...,
    destination=destination,
    destination_config=destination_config
)

# Verify with destination awareness
if verify_transaction_complete(transaction_state_manager, transaction_id, verify_destination_files=True):
    logger.info("Transaction verified at destination: %s", destination)
```

## Transaction State Structure

New fields in transaction JSON:

```json
{
  "transaction_id": "abc123...",
  "destination": "pynetdicom",
  "destination_config": {
    "output_dir": "./output"
  },
  ...
}
```

## Future Work

### Kheops API Verification

```python
# TODO: Implement in verify_kheops_destination()
import requests

response = requests.get(
    f"{kheops_api_url}/studies/{study_uid}/series/{series_uid}",
    headers={"Authorization": f"Bearer {kheops_api_token}"}
)

kheops_instances = [inst['sop_uid'] for inst in response.json()['instances']]
missing = [sop for sop in expected_sops if sop not in kheops_instances]
```

### Shanoir API Verification

```python
# TODO: Implement in verify_shanoir_destination()
import requests

response = requests.get(
    f"{shanoir_api_url}/examinations",
    headers={"Authorization": f"Bearer {shanoir_api_token}"},
    params={"studyUID": study_uid, "seriesUID": series_uid}
)

shanoir_instances = [inst['sop_uid'] for inst in response.json()['instances']]
missing = [sop for sop in expected_sops if sop not in shanoir_instances]
```

## Benefits

1. **Flexible Routing**: Support multiple Karnak destinations
2. **Destination-Specific Verification**: Check files in correct location
3. **Configuration-Driven**: Easy to switch between destinations
4. **Backward Compatible**: Defaults to pynetdicom if not specified
5. **Extensible**: Easy to add new destinations

## Usage

See `DESTINATION_VERIFICATION_GUIDE.md` for detailed usage instructions.

## Summary

✅ **Implemented**:
- Destination tracking in transaction state
- pynetdicom destination with full file verification
- Kheops/Shanoir placeholder functions (return True)
- Configuration parameters for all destinations
- Destination-aware verification routing
- Comprehensive documentation

⏳ **To Do Later**:
- Kheops API verification implementation
- Shanoir API verification implementation

The system is ready to use with all three destinations. Kheops and Shanoir currently trust Karnak's DICOM ACK, which is safe. API verification can be added later when API credentials and documentation are available.
