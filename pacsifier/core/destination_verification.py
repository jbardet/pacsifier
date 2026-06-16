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

"""Destination-specific verification for Karnak gateway outputs."""

import os
from pathlib import Path
from typing import Dict, List, Optional, Any

try:
    from pydicom import dcmread
    from pydicom.errors import InvalidDicomError
except ImportError:
    dcmread = None
    InvalidDicomError = Exception

from pacsifier.core.logger import get_logger
from pacsifier.core.checksum import calculate_dicom_checksum


def verify_pynetdicom_destination(
    transaction_state_manager,
    transaction_id: str,
    output_dir: str,
    logger=None
) -> Dict[str, Any]:
    """Verify instances received via pynetdicom listener (local files destination).
    
    This verification checks the count of DICOM files in the output directory.
    Note: Karnak changes Study/Series/SOP Instance UIDs, so we only verify by count,
    not by matching specific UIDs.
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        transaction_id: Transaction identifier
        output_dir: Directory where pynetdicom listener saves files
        logger: Optional logger instance
        
    Returns:
        Dictionary with verification results
    """
    if logger is None:
        logger = get_logger("destination_verification")
    
    transaction_data = transaction_state_manager.get_transaction_status(transaction_id)
    if not transaction_data:
        return {"error": "Transaction not found", "verified": 0, "missing": []}
    
    output_path = Path(output_dir)
    if not output_path.exists():
        logger.warning("Output directory does not exist: %s", output_dir)
        return {"error": "Output directory not found", "verified": 0, "missing": []}
    
    # Count DICOM files recursively (Karnak changes UIDs, so we can't match by UID)
    dicom_file_count = 0
    for dicom_file in output_path.rglob("*.dcm"):
        # Just verify it's a valid file, don't read UIDs
        if dicom_file.is_file():
            dicom_file_count += 1
    
    expected_count = transaction_data['expected_instances']
    verified = min(dicom_file_count, expected_count)  # Can't verify more than expected
    missing_count = max(0, expected_count - dicom_file_count)
    
    logger.info(
        "Found %d DICOM files in output directory (expected %d)",
        dicom_file_count, expected_count
    )
    
    return {
        "verified": verified,
        "files_found": dicom_file_count,
        "missing": missing_count,  # Count of missing files (integer)
        "checksum_mismatches": [],  # Not checking checksums since UIDs change
        "total_expected": expected_count,
        "note": "Verification by count only (Karnak changes Study/Series/SOP Instance UIDs)"
    }


def verify_kheops_destination(
    transaction_state_manager,
    transaction_id: str,
    kheops_api_url: Optional[str] = None,
    kheops_api_token: Optional[str] = None,
    logger=None
) -> Dict[str, Any]:
    """Verify instances sent to Kheops.
    
    TODO: Implement Kheops API verification when API credentials are provided.
    For now, returns True (trusts Karnak's DICOM ACK).
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        transaction_id: Transaction identifier
        kheops_api_url: Kheops API URL (optional, for future API integration)
        kheops_api_token: Kheops API token (optional)
        logger: Optional logger instance
        
    Returns:
        Dictionary with verification results
    """
    if logger is None:
        logger = get_logger("destination_verification")
    
    transaction_data = transaction_state_manager.get_transaction_status(transaction_id)
    if not transaction_data:
        return {"error": "Transaction not found", "verified": 0, "missing": []}
    
    # For now, trust Karnak's DICOM status response
    # TODO: Implement Kheops API check if API credentials provided
    # - Query Kheops API for study/series
    # - Verify all SOP Instance UIDs exist
    # - Return actual verification results
    
    completed = transaction_data['summary'].get('completed', 0)
    expected = transaction_data['expected_instances']
    
    logger.info("Kheops verification: trusting Karnak ACK (API verification not yet implemented)")
    
    return {
        "verified": completed,  # Trust Karnak's response for now
        "missing": [],
        "api_verification": False,  # API verification not implemented
        "total_expected": expected,
        "note": "Verification based on Karnak ACK. API verification not yet implemented."
    }


def verify_shanoir_destination(
    transaction_state_manager,
    transaction_id: str,
    shanoir_api_url: Optional[str] = None,
    shanoir_api_token: Optional[str] = None,
    logger=None
) -> Dict[str, Any]:
    """Verify instances sent to Shanoir-ng.
    
    TODO: Implement Shanoir API verification when API credentials are provided.
    For now, returns True (trusts Karnak's DICOM ACK).
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        transaction_id: Transaction identifier
        shanoir_api_url: Shanoir-ng API URL (optional, for future API integration)
        shanoir_api_token: Shanoir-ng API token (optional)
        logger: Optional logger instance
        
    Returns:
        Dictionary with verification results
    """
    if logger is None:
        logger = get_logger("destination_verification")
    
    transaction_data = transaction_state_manager.get_transaction_status(transaction_id)
    if not transaction_data:
        return {"error": "Transaction not found", "verified": 0, "missing": []}
    
    # For now, trust Karnak's DICOM status response
    # TODO: Implement Shanoir API check if API credentials provided
    # - Query Shanoir API for study/series
    # - Verify all SOP Instance UIDs exist
    # - Return actual verification results
    
    completed = transaction_data['summary'].get('completed', 0)
    expected = transaction_data['expected_instances']
    
    logger.info("Shanoir verification: trusting Karnak ACK (API verification not yet implemented)")
    
    return {
        "verified": completed,  # Trust Karnak's response for now
        "missing": [],
        "api_verification": False,  # API verification not implemented
        "total_expected": expected,
        "note": "Verification based on Karnak ACK. API verification not yet implemented."
    }


def verify_destination(
    transaction_state_manager,
    transaction_id: str,
    destination: str,
    destination_config: Optional[Dict[str, Any]] = None,
    logger=None
) -> Dict[str, Any]:
    """Verify transaction based on destination type.
    
    This is the main entry point for destination-aware verification.
    It routes to the appropriate verification function based on destination.
    
    Args:
        transaction_state_manager: TransactionStateManager instance
        transaction_id: Transaction identifier
        destination: Destination type ('pynetdicom', 'kheops', 'shanoir')
            - 'pynetdicom': Local files via pynetdicom listener
            - 'kheops': Kheops PACS system
            - 'shanoir': Shanoir-ng database
        destination_config: Optional configuration dict with destination-specific settings:
            - For 'pynetdicom': {'output_dir': '/path/to/output'}
            - For 'kheops': {'api_url': '...', 'api_token': '...'}
            - For 'shanoir': {'api_url': '...', 'api_token': '...'}
        logger: Optional logger instance
        
    Returns:
        Dictionary with verification results
    """
    if logger is None:
        logger = get_logger("destination_verification")
    
    if destination == 'pynetdicom':
        output_dir = destination_config.get('output_dir') if destination_config else None
        if not output_dir:
            return {"error": "output_dir required for pynetdicom destination"}
        return verify_pynetdicom_destination(
            transaction_state_manager, transaction_id, output_dir, logger
        )
    
    elif destination == 'kheops':
        api_url = destination_config.get('api_url') if destination_config else None
        api_token = destination_config.get('api_token') if destination_config else None
        return verify_kheops_destination(
            transaction_state_manager, transaction_id, api_url, api_token, logger
        )
    
    elif destination == 'shanoir':
        api_url = destination_config.get('api_url') if destination_config else None
        api_token = destination_config.get('api_token') if destination_config else None
        return verify_shanoir_destination(
            transaction_state_manager, transaction_id, api_url, api_token, logger
        )
    
    else:
        logger.error("Unknown destination type: %s", destination)
        return {"error": f"Unknown destination: {destination}"}
