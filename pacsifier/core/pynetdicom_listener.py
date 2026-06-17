#!/usr/bin/env python3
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

"""Shared pynetdicom Storage SCP listener functionality."""

import os
import re
import unicodedata
from datetime import datetime
from pynetdicom import AE, evt
from pynetdicom.sop_class import CTImageStorage, MRImageStorage, SecondaryCaptureImageStorage

from pacsifier.core.logger import get_logger
from pacsifier.core.log_sanitizer import (
    sanitize_phi,
    should_sanitize_logs,
    get_sanitize_mode,
)


def handle_store(event, output_dir, organize_by_metadata=False):
    """Handle incoming C-STORE requests.
    
    Args:
        event: The C-STORE event from pynetdicom
        output_dir: Base output directory. If organize_by_metadata is True, files will be
                   organized into subdirectories based on DICOM metadata.
        organize_by_metadata: If True, organize files into subdirectories based on DICOM metadata
                             (PatientID, StudyDate, SeriesNumber, SeriesDescription).
    """
    # Get the dataset from the event
    dataset = event.dataset

    if organize_by_metadata:
        # Organize files by DICOM metadata to match pacsifier's directory structure
        # Structure: output_dir/sub-{PatientID}/ses-{StudyDate}/{SeriesNumber}-{SeriesDescription}/
        
        # Get DICOM attributes
        patient_id = dataset.get('PatientID', 'Unknown')
        study_date = dataset.get('StudyDate', '')
        study_time = dataset.get('StudyTime', '')
        series_number = dataset.get('SeriesNumber', '0')
        series_description = dataset.get('SeriesDescription', '')
        
        # Sanitize patient ID (same logic as in pacsifier.py)
        my_re_clean = re.compile("[^0-9a-zA-Z]+")  # keep only alphanums
        patientID_sanitized = my_re_clean.sub(
            "_",
            unicodedata.normalize("NFD", patient_id)
            .encode("ascii", "ignore")
            .decode("ascii"),
        )
        
        if patientID_sanitized == "":
            patientID_sanitized = "Unknown"
        
        # Build directory structure
        patient_dir = os.path.join(output_dir, "sub-" + patientID_sanitized)
        
        # Create session directory
        if len(study_date) > 0 and len(study_time) > 0:
            patient_study_output_dir = os.path.join(
                patient_dir, f'ses-{study_date + study_time}'
            )
        elif len(study_date) > 0:
            patient_study_output_dir = os.path.join(
                patient_dir, f'ses-{study_date}'
            )
        else:
            patient_study_output_dir = patient_dir
        
        # Sanitize series description
        folder_name = my_re_clean.sub(
            "_",
            unicodedata.normalize("NFD", series_description)
            .encode("ascii", "ignore")
            .decode("ascii"),
        )
        
        if folder_name == "":
            folder_name = "No_series_description"
        
        # Create series directory
        series_dir = os.path.join(
            patient_study_output_dir,
            str(series_number).zfill(5) + "-" + folder_name,
        )
        
        # Use series directory as output
        final_output_dir = series_dir
    else:
        # Use the provided output directory directly
        final_output_dir = output_dir
    
    # Create output directory if it doesn't exist
    os.makedirs(final_output_dir, exist_ok=True)

    # Generate filename based on SOP Instance UID
    sop_instance_uid = dataset.SOPInstanceUID
    filename = f"{sop_instance_uid}.dcm"
    filepath = os.path.join(final_output_dir, filename)

    # Persist the File Meta Information received with the C-STORE request so
    # the file written to disk is a conformant DICOM Part-10 file (preamble +
    # file meta). pydicom 3.x requires file_meta for save_as; harmless on 2.x.
    dataset.file_meta = event.file_meta
    dataset.save_as(filepath, write_like_original=False)

    logger = get_logger("pynetdicom.listener")
    
    # Sanitize filepath if it contains patient IDs
    sanitize_mode = get_sanitize_mode()
    hash_phi = (sanitize_mode == 'hash')
    
    if should_sanitize_logs() and sanitize_mode != 'none':
        sanitized_filepath = sanitize_phi(filepath, hash_phi=hash_phi)
        logger.info("Received and saved: %s", sanitized_filepath)
        logger.debug(
            "Patient ID: %s, Study Date: %s, Series Description: %s",
            sanitize_phi(str(dataset.get('PatientID', 'Unknown')), hash_phi=hash_phi),
            sanitize_phi(str(dataset.get('StudyDate', 'Unknown')), hash_phi=hash_phi),
            sanitize_phi(str(dataset.get('SeriesDescription', 'Unknown')), hash_phi=hash_phi)
        )
    else:
        logger.info("Received and saved: %s", filepath)
        logger.debug(
            "Patient ID: %s, Study Date: %s, Series Description: %s",
            dataset.get('PatientID', 'Unknown'),
            dataset.get('StudyDate', 'Unknown'),
            dataset.get('SeriesDescription', 'Unknown')
        )

    # Return success status
    return 0x0000


def create_ae():
    """Create and configure Application Entity for pynetdicom listener."""
    ae = AE()
    
    # Add essential supported presentation contexts
    ae.add_supported_context(CTImageStorage)
    ae.add_supported_context(MRImageStorage)
    ae.add_supported_context(SecondaryCaptureImageStorage)
    
    # Add common DICOM storage SOP classes that are most likely to be used
    from pynetdicom.sop_class import (
        ComputedRadiographyImageStorage,
        DigitalXRayImageStorageForPresentation,
        DigitalXRayImageStorageForProcessing,
        UltrasoundImageStorage,
        NuclearMedicineImageStorage,
        PositronEmissionTomographyImageStorage,
        RTImageStorage,
        RTDoseStorage,
        RTStructureSetStorage,
        RTPlanStorage,
        BasicTextSRStorage,
        EnhancedSRStorage,
        ComprehensiveSRStorage,
        EncapsulatedPDFStorage,
        PatientRootQueryRetrieveInformationModelMove,
    )
    
    # Add the SOP classes
    sop_classes = [
        ComputedRadiographyImageStorage,
        DigitalXRayImageStorageForPresentation,
        DigitalXRayImageStorageForProcessing,
        UltrasoundImageStorage,
        NuclearMedicineImageStorage,
        PositronEmissionTomographyImageStorage,
        RTImageStorage,
        RTDoseStorage,
        RTStructureSetStorage,
        RTPlanStorage,
        BasicTextSRStorage,
        EnhancedSRStorage,
        ComprehensiveSRStorage,
        EncapsulatedPDFStorage,
        PatientRootQueryRetrieveInformationModelMove,
    ]
    
    for sop_class in sop_classes:
        ae.add_supported_context(sop_class)
    
    return ae


def start_listener(address, port, aet, output_dir):
    """Start the pynetdicom listener server."""
    logger = get_logger("pynetdicom.listener")
    
    # Create Application Entity
    ae = create_ae()
    
    # Start the SCP
    logger.info("Starting pynetdicom listener...")
    logger.info("Address: %s", address)
    logger.info("Port: %s", port)
    logger.info("AET: %s", aet)
    logger.info("Output directory: %s", output_dir)
    logger.info("Started at: %s", datetime.now())
    
    try:
        listener_address = str(address) if address else "0.0.0.0"
        listener_port = int(port) if port else 4000

        logger.info("Binding to %s:%s", listener_address, listener_port)
        ae.start_server(
            (listener_address, listener_port),
            ae_title=aet,
            evt_handlers=[(evt.EVT_C_STORE, lambda event: handle_store(event, output_dir))],
            block=True,
        )
    except KeyboardInterrupt:
        logger.info("Shutting down listener (KeyboardInterrupt)...")
        ae.shutdown()
    except Exception as e:
        logger.exception("Error starting listener: %s", e)
        raise  # Re-raise instead of calling sys.exit(1) which would kill the whole process
