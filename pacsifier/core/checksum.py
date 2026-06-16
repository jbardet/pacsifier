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

"""DICOM checksum calculation and validation for data integrity verification."""

import hashlib
from typing import Optional
from pydicom import Dataset


def calculate_dicom_checksum(dataset: Dataset, use_pixel_data: bool = True) -> str:
    """Calculate SHA256 checksum of a DICOM instance.
    
    The checksum is calculated from critical DICOM attributes that should remain
    consistent through depersonalization:
    - SOP Instance UID (unique identifier)
    - Pixel Data (if present and use_pixel_data=True)
    - Image dimensions and properties
    - Modality
    
    Excludes time-varying attributes like timestamps that may change during processing.
    
    Args:
        dataset: PyDICOM Dataset object
        use_pixel_data: Whether to include pixel data in checksum (default: True)
        
    Returns:
        SHA256 checksum as hexadecimal string with 'sha256:' prefix
    """
    hasher = hashlib.sha256()
    
    # Critical attributes to include in checksum
    critical_attributes = [
        'SOPInstanceUID',          # (0008,0018) - Unique instance identifier
        'SOPClassUID',             # (0008,0016) - Type of DICOM object
        'Modality',                # (0008,0060) - Imaging modality
        'SeriesInstanceUID',       # (0020,000E) - Series identifier
        'StudyInstanceUID',        # (0020,000D) - Study identifier
        'Rows',                    # (0028,0010) - Image height
        'Columns',                 # (0028,0011) - Image width
        'BitsAllocated',           # (0028,0100) - Bits per pixel
        'BitsStored',              # (0028,0101) - Actual bits used
        'HighBit',                 # (0028,0102) - High bit position
        'PixelRepresentation',     # (0028,0103) - Signed/unsigned
        'SamplesPerPixel',         # (0028,0002) - Color components
        'PhotometricInterpretation', # (0028,0004) - Color space
    ]
    
    # Add critical attributes to hash
    for attr in critical_attributes:
        if hasattr(dataset, attr):
            value = getattr(dataset, attr)
            if value is not None:
                # Convert to string and encode
                value_str = str(value)
                hasher.update(attr.encode('utf-8'))
                hasher.update(value_str.encode('utf-8'))
    
    # Include pixel data if requested and present
    if use_pixel_data and hasattr(dataset, 'PixelData'):
        pixel_data = dataset.PixelData
        if pixel_data is not None:
            hasher.update(b'PixelData')
            hasher.update(pixel_data)
    
    # Return checksum with prefix
    return f"sha256:{hasher.hexdigest()}"


def verify_dicom_integrity(
    dataset: Dataset,
    expected_checksum: str,
    use_pixel_data: bool = True
) -> bool:
    """Verify DICOM instance integrity by comparing checksums.
    
    Args:
        dataset: PyDICOM Dataset object to verify
        expected_checksum: Expected checksum value (with 'sha256:' prefix)
        use_pixel_data: Whether to include pixel data in checksum verification
        
    Returns:
        True if checksums match, False otherwise
    """
    calculated_checksum = calculate_dicom_checksum(dataset, use_pixel_data=use_pixel_data)
    return calculated_checksum == expected_checksum


def calculate_file_checksum(filepath: str) -> str:
    """Calculate SHA256 checksum of entire DICOM file.
    
    This is a simpler but less flexible approach that checksums the entire file,
    including all metadata. Use this when you need exact file verification.
    
    Args:
        filepath: Path to DICOM file
        
    Returns:
        SHA256 checksum as hexadecimal string with 'sha256:' prefix
    """
    hasher = hashlib.sha256()
    
    with open(filepath, 'rb') as f:
        # Read in chunks to handle large files
        while chunk := f.read(8192):
            hasher.update(chunk)
    
    return f"sha256:{hasher.hexdigest()}"


def compare_checksums(checksum1: str, checksum2: str) -> bool:
    """Compare two checksum strings.
    
    Args:
        checksum1: First checksum
        checksum2: Second checksum
        
    Returns:
        True if checksums match, False otherwise
    """
    # Remove prefix if present
    c1 = checksum1.replace('sha256:', '')
    c2 = checksum2.replace('sha256:', '')
    
    return c1.lower() == c2.lower()


def validate_checksum_format(checksum: str) -> bool:
    """Validate that a checksum string has the correct format.
    
    Args:
        checksum: Checksum string to validate
        
    Returns:
        True if format is valid, False otherwise
    """
    if not checksum:
        return False
    
    # Check for prefix
    if not checksum.startswith('sha256:'):
        return False
    
    # Extract hash part
    hash_part = checksum.replace('sha256:', '')
    
    # SHA256 produces 64 hexadecimal characters
    if len(hash_part) != 64:
        return False
    
    # Verify all characters are hexadecimal
    try:
        int(hash_part, 16)
        return True
    except ValueError:
        return False
