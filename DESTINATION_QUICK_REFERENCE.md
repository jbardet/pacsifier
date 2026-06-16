# Destination-Aware Verification - Quick Reference

## Configuration

Add to `config.json`:

```json
{
  "karnak_destination": "pynetdicom",  // or "kheops" or "shanoir"
  
  // For Kheops
  "kheops_api_url": "https://kheops.example.com/api",
  "kheops_api_token": "your-token",
  
  // For Shanoir
  "shanoir_api_url": "https://shanoir.example.com/api",
  "shanoir_api_token": "your-token"
}
```

## Destinations

| Destination | Description | Verification | Status |
|-------------|-------------|--------------|--------|
| `pynetdicom` | Local files via pynetdicom listener | ✅ Full (files + checksums) | Implemented |
| `kheops` | Kheops PACS system | ⏳ Trusts Karnak ACK | Placeholder |
| `shanoir` | Shanoir-ng database | ⏳ Trusts Karnak ACK | Placeholder |

## Code Changes

### 1. Create Transaction with Destination

```python
# Get destination from config
destination = parameters.get('karnak_destination', 'pynetdicom')

# Prepare destination config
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

# Create transaction
transaction_state_manager.create_transaction(
    transaction_id=transaction_id,
    study_uid=study_uid,
    series_uid=series_uid,
    patient_id=patient_id,
    sop_instance_uids=sop_uids,
    destination=destination,              # NEW
    destination_config=destination_config  # NEW
)
```

### 2. Verify with Destination Awareness

```python
# Basic verification (state only)
is_complete = verify_transaction_complete(
    transaction_state_manager,
    transaction_id
)

# Full verification (includes destination file check)
is_complete = verify_transaction_complete(
    transaction_state_manager,
    transaction_id,
    verify_destination_files=True  # NEW
)
```

### 3. Manual Verification

```python
from pacsifier.core.destination_verification import verify_destination

result = verify_destination(
    transaction_state_manager,
    transaction_id,
    destination='pynetdicom',
    destination_config={'output_dir': './output'}
)

print(f"Verified: {result['verified']}/{result['total_expected']}")
print(f"Missing: {result['missing']}")
```

## Files Modified

- ✅ `pacsifier/core/destination_verification.py` - NEW
- ✅ `pacsifier/core/transaction_state.py` - Added destination params
- ✅ `pacsifier/core/verification.py` - Added destination-aware verification
- ✅ `pacsifier/core/dcmtk/commands.py` - Added destination params
- ✅ `pacsifier/core/sanity_checks.py` - Added config params

## Verification Results

### pynetdicom
```json
{
  "verified": 245,
  "missing": ["1.2.3.6.2"],
  "checksum_mismatches": [],
  "total_expected": 247
}
```

### kheops / shanoir
```json
{
  "verified": 247,
  "missing": [],
  "api_verification": false,
  "total_expected": 247,
  "note": "Verification based on Karnak ACK. API verification not yet implemented."
}
```

## Next Steps

1. Use `pynetdicom` for full verification with local files
2. Use `kheops`/`shanoir` - currently trusts Karnak ACK (safe)
3. Later: Implement API verification for Kheops/Shanoir

## Full Documentation

- **Complete Guide**: `DESTINATION_VERIFICATION_GUIDE.md`
- **Implementation Details**: `DESTINATION_IMPLEMENTATION_SUMMARY.md`
