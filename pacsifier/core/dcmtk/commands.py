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

"""This module contains functions to execute DCMTK commands."""

import os
import warnings
import shlex
import subprocess
import platform
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional
# from typing import List  # Not needed for current implementation

from pacsifier.core.sanity_checks import (
    check_parameters_inputs,
    check_ids,
    check_server_address,
    check_port,
    check_AET,
    check_query_retrieval_level,
)
from pacsifier.core.logger import get_logger
from pacsifier.core.log_sanitizer import (
    sanitize_phi,
    should_sanitize_logs,
    get_sanitize_mode,
)

warnings.filterwarnings("ignore")


# Query default parameters
PATIENT_ID = '"PAT004"'
STUDY_INSTANCE_UID, SERIES_INSTANCE_UID, OUTPUT_DIR = (
    '"1.2.276.0.7230010.3.1.4.2032403683.11008.1512470699.461"',
    '"1.2.276.0.7230010.3.1.4.2032403683.11008.1512470699.462"',
    ".",
)
PARAMETERS = "88.202.185.144 104 -aec theServerAET -aet MY_AET"


def echo(
    server_address: str = "www.dicomserver.co.uk",
    port: int = 104,
    server_aet: str = "theServertAET",
    aet: str = "AET",
    log_dir: str = os.path.join(OUTPUT_DIR, "logs"),
    timeout: int = 10,
) -> str:
    """Checks that the PACS server can be reached and accepts associations.

    Args:
        server_address: PACS server IP address.
        port: PACS server port for incoming requests. Default is 104.
        server_aet: PACS server AET. Default is "theServerAET".
        aet: AET of the calling entity. Default is "AET".
        log_dir: Folder for the logs where the log file (log.txt) and
                    the fails file (fails.txt) produced by run() will be written.
                    Default is "./logs" e.g. the logs/ folder in the current working directory.
        timeout: time in seconds to wait for a response from the server. Default is 30.

    Returns:
        string: The log lines.

    """
    check_server_address(server_address)
    check_port(port)
    check_AET(server_aet, server=True)
    check_AET(aet)

    echo_command = f'echoscu -ll trace --timeout {timeout} -aec "{server_aet}" -aet "{aet}" {server_address} {port}'

    return run(
        query=echo_command,
        log_dir=log_dir,
    )


def find(
    aet: str,
    server_address: str = "www.dicomserver.co.uk",
    server_aet: str = "theServerAET",
    port: int = 104,
    query_retrieval_level: str = "SERIES",
    patient_id: str = "",
    study_uid: str = "",
    series_instance_uid: str = "",
    series_description: str = "",
    protocol_name: str = "",
    acquisition_date: str = "",
    patient_name: str = "",
    patient_birthdate: str = "",
    study_date: str = "",
    device_serial_number: str = "",
    modality: str = "",
    image_type: str = "",
    study_description: str = "",
    accession_number: str = "",
    sequence_name: str = "",
    log_dir: str = os.path.join(OUTPUT_DIR, "logs"),
) -> str:
    """Builds a query for findscu of QueryRetrieveLevel of series using the parameters passed as arguments.

    Args:
        aet: called AET.
        server_address: PACS server IP address. Default is "www.dicomserver.co.uk".
        server_aet: PACS server AET. Default is "theServerAET".
        port: PACS server port for incoming requests. Default is 104.
        query_retrieval_level: query retrieval level which can only take values in
                           {SERIES, STRUDY, PATIENT, IMAGE}. Default is "SERIES".
        patient_id: patient id. Default is "".
        study_uid: study unique identifier. Default is "".
        series_instance_uid: series Instance UID. Default is "".
        series_description: series Description. Default is "".
        protocol_name: protocol name. Default is "".
        acquisition_date: acquisition date. Default is "".
        patient_name: patient's name. Default is "".
        patient_birthdate: patient's birth date. Default is "".
        study_date: study Date. Default is "".
        device_serial_number: MRI device serial number. Default is "".
        modality: modality. Default is "".
        image_type: image type. Default is "".
        study_description: description of the study. Default is "".
        accession_number: accession number. Default is "".
        sequence_name: sequence name. Default is "".
        log_dir: Folder for the logs where the log file (log.txt) and
                 the fails file (fails.txt) produced by run() will be written.
                 Default is "./logs" e.g. the logs/ folder in the current working directory.

    Returns:
        string: The log lines.

    """

    check_ids(patient_id)
    check_ids(study_uid, attribute="Study instance UID")
    check_ids(series_instance_uid, attribute="Series instance UID")
    check_port(port)
    check_query_retrieval_level(query_retrieval_level)

    modified_params = replace_default_params(
        PARAMETERS, aet, server_address, server_aet, port
    )

    find_command = (
        f"findscu -v {modified_params} --study "
        f"-k QueryRetrieveLevel={query_retrieval_level} -k 0010,0020={patient_id} "
        f"-k 20,11 -k 10,10 -k 10,1010 -k 0020,000d={study_uid} --key 0020,000e={series_instance_uid} "
        f"--key 0008,103E={series_description} --key 18,1030={protocol_name} --key 8,22={acquisition_date} "
        f"--key 0008,0020={study_date} --key 0010,0010={patient_name} --key 10,30={patient_birthdate} "
        f"--key 8,30 --key 18,1000={device_serial_number} --key 8,60={modality} --key 8,8={image_type} "
        f"--key 8,1030={study_description} --key 8,50={accession_number} --key 18,24={sequence_name}"
    )

    return run(
        query=find_command,
        log_dir=log_dir,
    )


def get(
    aet: str,
    study_date: str,
    server_address: str = "www.dicomserver.co.uk",
    server_aet: str = "theServerAET",
    port: int = 104,
    patient_id: str = PATIENT_ID,
    study_instance_uid: str = STUDY_INSTANCE_UID,
    series_instance_uid: str = SERIES_INSTANCE_UID,
    sop_instance_uid: str = None,
    move_port: int = 4006,
    output_dir: str = OUTPUT_DIR,
    log_dir: str = os.path.join(OUTPUT_DIR, "logs"),
    command_file: str = None,
) -> str:
    """Builds a query for movescu.

    Args:
        aet: called AET.
        study_date: study date.
        server_address: PACS server IP address. Default is "www.dicomserver.co.uk".
        server_aet: PACS server AET. Default is "theServerAET".
        port: PACS server port for incoming requests. Default is 104.
        patient_id: patient id. Default is pacsifier.core.execute_commands.patient_id.
        study_instance_uid: study instance unique idetifier. Default is
                          pacsifier.core.execute_commands.study_instance_uid.
        series_instance_uid: series instance unique identifier. Default is
                           pacsifier.core.execute_commands.series_instance_uid.
        sop_instance_uid: Optional SOP instance unique identifier for instance-level transfer.
        move_port: port used for movescu command. Default is 4006.
        output_dir: directory of output files. Default is "." e.g. the current working directory.
        log_dir: Folder for the logs where the log file (log.txt) and
                 the fails file (fails.txt) produced by run() will be written.
                 Default is "./logs" e.g. the logs/ folder in the current working directory.
        command_file: Optional path to file where commands will be written instead of executed.
                     If provided, returns the command string instead of executing it.

    Returns:
        string: The log lines from execution, or the command string if command_file is provided.

    """
    check_ids(patient_id)
    check_ids(series_instance_uid, attribute="Series instance UID")
    check_ids(study_instance_uid, attribute="Study instance UID")
    if sop_instance_uid:
        check_ids(sop_instance_uid, attribute="SOP instance UID")
    check_port(move_port)
    check_port(port)

    modified_params = replace_default_params(
        PARAMETERS, aet, server_address, server_aet, port
    )

    # Determine query retrieval level based on whether SOP UID is specified
    if sop_instance_uid:
        # Instance-level query
        move_command = (
            f'movescu -ll debug {modified_params} -aem "{aet}" -k 0008,0052="IMAGE" '
            f"--key 0010,0020={patient_id} --key 0020,000d={study_instance_uid} "
            f"--key 0020,000e={series_instance_uid} --key 0008,0018={sop_instance_uid} "
            f"--key 0008,0020={study_date} "
            f"--port {move_port} -od {output_dir}"
        )
    else:
        # Series-level query (original behavior)
        move_command = (
            f'movescu -ll debug {modified_params} -aem "{aet}" -k 0008,0052="PATIENT" --patient '
            f"--key 0010,0020={patient_id} --key 0020,000d={study_instance_uid} "
            f"--key 0020,000e={series_instance_uid} --key 0008,0020={study_date} "
            f"--port {move_port} -od {output_dir}"
        )
    
    logger = get_logger("commands")
    logger.debug("Generated move command: %s", move_command)

    # If command_file is provided, return command instead of executing
    if command_file:
        return move_command
    else:
        return run(
            query=move_command,
            log_dir=log_dir,
        )


def parse_dicom_status(output_lines: str) -> tuple:
    """Parse DICOM status codes from movescu output.
    
    Args:
        output_lines: Output lines from movescu command
        
    Returns:
        Tuple of (success: bool, status_code: str, error_message: str)
    """
    if not output_lines:
        return False, "unknown", "No output from movescu"
    
    lines = output_lines if isinstance(output_lines, list) else output_lines.split('\n')
    
    # Look for status codes in output
    for line in lines:
        line_lower = line.lower()
        
        # Success indicators
        if 'status: success' in line_lower or '0x0000' in line:
            return True, "0x0000", ""
        
        # Pending (sub-operations continuing)
        if '0xff00' in line or 'pending' in line_lower:
            continue  # Keep looking for final status
        
        # Failure indicators
        if 'status: failure' in line_lower or 'error' in line_lower:
            # Extract error message
            error_msg = line.strip()
            # Look for specific error codes
            if '0xc' in line.lower():  # 0xC000-0xCFFF range
                return False, "0xC000", error_msg
            elif '0xa7' in line.lower():  # 0xA700-0xA7FF range
                return False, "0xA700", error_msg
            else:
                return False, "error", error_msg
        
        # Timeout
        if 'timeout' in line_lower:
            return False, "timeout", line.strip()
        
        # Connection refused/failed
        if 'refused' in line_lower or 'cannot connect' in line_lower:
            return False, "connection_failed", line.strip()
    
    # If we get here, assume success if no explicit errors found
    return True, "0x0000", ""


def send_to_karnak(
    aet: str = None,
    study_date: str = "",
    karnak_address: str = "",
    karnak_port: int = 0,
    karnak_aet: str = "",
    pynetdicom_port: int = 0,
    pynetdicom_aet: str = "",
    patient_id: str = PATIENT_ID,
    study_instance_uid: str = STUDY_INSTANCE_UID,
    series_instance_uid: str = SERIES_INSTANCE_UID,
    sop_instance_uid: str = None,
    log_dir: str = os.path.join(OUTPUT_DIR, "logs"),
    command_file: str = None,
    transaction_state_manager=None,
    transaction_id: str = None,
    destination: str = 'pynetdicom',
    destination_config: dict = None,
) -> str:
    """Builds a movescu command to send data to Karnak for depersonalization with return flow.

    Uses movescu with the -aem option to send data to Karnak, which then sends
    the processed data back to a local pynetdicom listener. This creates a
    bidirectional flow: Local -> Karnak -> Local pynetdicom listener.

    Args:
        aet: called AET (from PACS configuration). Optional - if None, -aet parameter is omitted.
        study_date: study date.
        patient_id: patient id. Default is pacsifier.core.execute_commands.patient_id.
        study_instance_uid: study instance unique identifier. Default is
                          pacsifier.core.execute_commands.study_instance_uid.
        series_instance_uid: series instance unique identifier. Default is
                           pacsifier.core.execute_commands.series_instance_uid.
        sop_instance_uid: Optional SOP instance unique identifier for instance-level transfer.
        karnak_address: Karnak server address.
        karnak_port: port for Karnak service.
        karnak_aet: Karnak AET.
        pynetdicom_port: Local pynetdicom listener port.
        pynetdicom_aet: Local pynetdicom listener AET (Forward AETitle). Required.
        log_dir: Folder for the logs where the log file (log.txt) and
                 the fails file (fails.txt) produced by run() will be written.
                 Default is "./logs" e.g. the logs/ folder in the current working directory.
        command_file: Optional path to file where commands will be written instead of executed.
                     If provided, returns the command string instead of executing it.
        transaction_state_manager: Optional TransactionStateManager for state tracking.
        transaction_id: Optional transaction ID for state tracking.
        destination: Karnak destination type ('pynetdicom', 'kheops', 'shanoir'). Default: 'pynetdicom'.
        destination_config: Optional destination-specific configuration dict.

    Returns:
        string: The log lines from execution, or the command string if command_file is provided.

    """
    check_ids(patient_id)
    check_ids(series_instance_uid, attribute="Series instance UID")
    check_ids(study_instance_uid, attribute="Study instance UID")
    if sop_instance_uid:
        check_ids(sop_instance_uid, attribute="SOP instance UID")
    check_port(karnak_port)
    check_port(pynetdicom_port)

    # Validate that pynetdicom_aet (forward AET) is always provided
    if not pynetdicom_aet:
        raise ValueError("pynetdicom_aet (Forward AETitle) is required for Karnak mode")

    # Build the base command
    karnak_command = f'movescu -ll debug {karnak_address} {karnak_port} -aec "{karnak_aet}"'

    # Add source AET only if provided
    if aet:
        karnak_command += f' -aet "{aet}"'

    # Add forward AET (always required)
    # karnak_command += f' -aem "{pynetdicom_aet}"'

    # Determine query retrieval level based on whether SOP UID is specified
    if sop_instance_uid:
        # Instance-level query
        karnak_command += (
            f' -k 0008,0052="IMAGE" '
            f"--key 0010,0020={patient_id} --key 0020,000d={study_instance_uid} "
            f"--key 0020,000e={series_instance_uid} --key 0008,0018={sop_instance_uid} "
            f"--key 0008,0020={study_date} "
        )
    else:
        # Series-level query (original behavior)
        karnak_command += (
            f' -k 0008,0052="PATIENT" --patient '
            f"--key 0010,0020={patient_id} --key 0020,000d={study_instance_uid} "
            f"--key 0020,000e={series_instance_uid} --key 0008,0020={study_date} "
        )

    # If command_file is provided, return command instead of executing
    if command_file:
        return karnak_command
    else:
        # Update instance status to in_progress if transaction tracking is enabled
        if transaction_state_manager and transaction_id and sop_instance_uid:
            transaction_state_manager.update_instance_status(
                transaction_id,
                sop_instance_uid,
                "in_progress"
            )
        
        # Execute command
        output = run(
            query=karnak_command,
            log_dir=log_dir,
        )
        
        # Parse status and update transaction state if tracking is enabled
        if transaction_state_manager and transaction_id and sop_instance_uid:
            success, status_code, error_message = parse_dicom_status(output)
            
            if success:
                transaction_state_manager.update_instance_status(
                    transaction_id,
                    sop_instance_uid,
                    "completed"
                )
            else:
                transaction_state_manager.update_instance_status(
                    transaction_id,
                    sop_instance_uid,
                    "failed",
                    error_message=error_message or f"Status code: {status_code}"
                )
        
        return output


def move_remote(
    aet: str,
    study_date: str,
    server_address: str = "www.dicomserver.co.uk",
    server_aet: str = "theServerAET",
    port: int = 104,
    patient_id: str = PATIENT_ID,
    study_instance_uid: str = STUDY_INSTANCE_UID,
    series_instance_uid: str = SERIES_INSTANCE_UID,
    move_aet: str = "theMoveAET",
    log_dir: str = os.path.join(OUTPUT_DIR, "logs"),
) -> str:
    """Builds a query for movescu.

    Args:
        aet: called AET.
        study_date: study date.
        server_address: PACS server IP address. Default is "www.dicomserver.co.uk".
        server_aet: PACS server AET. Default is "theServerAET".
        port: PACS server port for incoming requests. Default is 104.
        patient_id: patient id. Default is pacsifier.core.execute_commands.patient_id.
        study_instance_uid: study instance unique idetifier. Default is
                          pacsifier.core.execute_commands.study_instance_uid.
        series_instance_uid: series instance unique identifier. Default is
                           pacsifier.core.execute_commands.series_instance_uid.
        move_aet: AET where to move the images. Default is "theMoveAET".
        log_dir: Folder for the logs where the log file (log.txt) and
                 the fails file (fails.txt) produced by run() will be written.
                 Default is "./logs" e.g. the logs/ folder in the current working directory.

    Returns:
        string: The log lines.

    """
    check_ids(patient_id)
    check_ids(series_instance_uid, attribute="Series instance UID")
    check_ids(study_instance_uid, attribute="Study instance UID")
    check_port(port)
    check_AET(move_aet)

    modified_params = replace_default_params(
        PARAMETERS, aet, server_address, server_aet, port
    )

    move_remote_command = (
        f'movescu -ll debug {modified_params} -aem "{move_aet}" -k 0008,0052="PATIENT" --patient '
        f"--key 0010,0020={patient_id} --key 0020,000d={study_instance_uid} "
        f"--key 0020,000e={series_instance_uid} --key 0008,0020={study_date}"
    )
    logger = get_logger("commands")
    logger.debug("Generated move remote command: %s", move_remote_command)

    return run(
        query=move_remote_command,
        log_dir=log_dir,
    )


def upload(
    aet: str,
    dicom_dir: str,
    server_address: str = "www.dicomserver.co.uk",
    server_aet: str = "theServerAET",
    port: int = 4242,
    log_dir: str = os.path.join(OUTPUT_DIR, "logs"),
):
    """Build a query for storescu to upload dicom files to a PACS server.

    Args:
        aet: called AET.
        dicom_dir: directory of dicom files to upload.
        server_address: PACS server IP address. Default is "www.dicomserver.co.uk".
        server_aet: PACS server AET. Default is "theServerAET".
        port: PACS server port for incoming requests. Default is 4242.
        log_dir: Folder for the logs where the log file (log.txt) and
                 the fails file (fails.txt) produced by run() will be written.
                 Default is "./logs" e.g. the logs/ folder in the current working directory.
    """
    check_port(port)
    check_AET(aet)
    check_server_address(server_address)
    check_AET(server_aet, server=True)

    upload_command = (
        f"storescu -ll debug {server_address} {port} "
        f'-aet "{aet}" -aec "{server_aet}" '
        f"--scan-directories {dicom_dir}"
    )

    return run(query=upload_command, log_dir=log_dir)


def write_file(results: str, file: str = "output.txt") -> None:
    """Writes results in file passed in parameters using the parameters passed as arguments.

    Args:
        results: a str of lines of logs
        file: path to text file where the log lines in results will be written

    """

    file = os.path.abspath(file)

    # Create containing directories if they do not exist
    if not os.path.exists(os.path.dirname(file)):
        os.makedirs(os.path.dirname(file), exist_ok=True)

    if not os.path.exists(file):
        # os.mknod(file) # not cross-platform - unsupported on os X without root
        f = open(file, "w", encoding="utf_8")
    else:
        f = open(file, "a", encoding="utf_8")
    for line in results:
        f.write(str(line) + "\n")
    f.close()


def replace_default_params(
    parameters: str, AET: str, server_address: str, server_aet: str, port: int
) -> str:
    """Helper function to replace default parameters in queries by new parameters.

    Args:
        parameters: The string containing default parameters for dicomserver
        AET: Called AET
        server_address: PACS server IP address
        server_aet: PACS server AET
        port: PACS server port for incoming requests
    Returns:
        string: modified parameters with input values.

    """
    check_parameters_inputs(AET, server_address, server_aet, port)

    return (
        parameters.replace("theServerAET", server_aet)
        .replace(" 104", " " + str(port))
        .replace("88.202.185.144", server_address)
        .replace("MY_AET", AET)
    )


def run(query: str, log_dir: str = ".", logger: Optional[logging.Logger] = None, timeout: int = 300) -> str:
    """Runs the command passed as parameter.

    Args:
        query: Query command line to be executed.
        log_dir: Directory where the log file (log.txt) and
                 the fails file (fails.txt) will be written.
                 Default is "." e.g. the current working directory.
        logger: Optional logger instance. If None, uses default logger.
        timeout: Timeout in seconds for command execution. Default is 300 (5 minutes).

    Returns:
        string: The log lines.

    Raises:
        ValueError: If command parsing fails
        RuntimeError: If command execution fails or times out
    """
    if logger is None:
        logger = get_logger("commands")

    # Create output directory if it does not exist
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    # Use timestamped log files to prevent unbounded growth
    timestamp = datetime.now().strftime("%Y%m%d")
    log_file = log_path / f"commands_{timestamp}.log"
    fails_file = log_path / f"fails_{timestamp}.log"

    try:
        # The replace in the line below is necessary for the windows deployment.
        cmd = shlex.split(query.replace("\\", "\\\\"))

        # Log command with metadata (sanitize PHI for security)
        sanitize_mode = get_sanitize_mode()
        hash_phi = (sanitize_mode == 'hash')
        
        if should_sanitize_logs() and sanitize_mode != 'none':
            sanitized_query = sanitize_phi(query, hash_phi=hash_phi)
            log_entry = {
                "timestamp": datetime.now().isoformat(),
                "command": sanitized_query,
                "status": "executing"
            }
            logger.debug("Executing command: %s...", sanitized_query[:100])
        else:
            log_entry = {
                "timestamp": datetime.now().isoformat(),
                "command": query,
                "status": "executing"
            }
            logger.debug("Executing command: %s...", query[:100])

        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry) + "\n")

    except ValueError as e:
        sanitize_mode = get_sanitize_mode()
        hash_phi = (sanitize_mode == 'hash')
        
        if should_sanitize_logs() and sanitize_mode != 'none':
            sanitized_query = sanitize_phi(query, hash_phi=hash_phi)
            error_msg = f"Command parsing error: {sanitized_query}"
        else:
            error_msg = f"Command parsing error: {query}"
        
        logger.error(error_msg, exc_info=True)
        # Log to fails file (sanitized)
        with open(fails_file, "a", encoding="utf-8") as f:
            fail_entry = {
                "timestamp": datetime.now().isoformat(),
                "command": sanitize_phi(query, hash_phi=hash_phi) if should_sanitize_logs() and sanitize_mode != 'none' else query,
                "error": "parsing_error",
                "message": str(e)
            }
            f.write(json.dumps(fail_entry) + "\n")
        raise ValueError(error_msg) from e

    try:
        if "Windows" in platform.platform():
            completed = subprocess.check_output(
                cmd,
                stderr=subprocess.PIPE,
                timeout=timeout
            )
            # Try UTF-8 first, fallback to latin1 with error handling
            try:
                lines = completed.decode("utf-8").splitlines()
            except UnicodeDecodeError:
                lines = completed.decode("latin1", errors="replace").splitlines()
        else:
            completed = subprocess.run(
                cmd,
                stderr=subprocess.PIPE,
                stdout=subprocess.PIPE,
                check=True,
                timeout=timeout
            )
            try:
                lines = completed.stderr.decode("utf-8").splitlines()
            except UnicodeDecodeError:
                lines = completed.stderr.decode("latin1", errors="replace").splitlines()

        lines = [line.replace("\x00", "") for line in lines]

        # Log success
        logger.info("Command succeeded: %s...", query[:100])

    except subprocess.TimeoutExpired as e:
        sanitize_mode = get_sanitize_mode()
        hash_phi = (sanitize_mode == 'hash')
        
        if should_sanitize_logs() and sanitize_mode != 'none':
            sanitized_query = sanitize_phi(query, hash_phi=hash_phi)
            logger.error("Command timeout after %ds: %s...", timeout, sanitized_query[:100])
        else:
            logger.error("Command timeout after %ds: %s...", timeout, query[:100])
        
        with open(fails_file, "a", encoding="utf-8") as f:
            fail_entry = {
                "timestamp": datetime.now().isoformat(),
                "command": sanitize_phi(query, hash_phi=hash_phi) if should_sanitize_logs() and sanitize_mode != 'none' else query,
                "error": "timeout",
                "timeout_seconds": timeout
            }
            f.write(json.dumps(fail_entry) + "\n")
        raise RuntimeError(f"Command timeout after {timeout}s") from e

    except subprocess.CalledProcessError as e:
        sanitize_mode = get_sanitize_mode()
        hash_phi = (sanitize_mode == 'hash')
        
        if should_sanitize_logs() and sanitize_mode != 'none':
            sanitized_query = sanitize_phi(query, hash_phi=hash_phi)
            logger.error(
                "Command failed: %s..., return code %d",
                sanitized_query[:100],
                e.returncode
            )
        else:
            logger.error(
                "Command failed: %s..., return code %d",
                query[:100],
                e.returncode
            )

        # Log detailed error information (sanitize stderr too)
        stderr_text = None
        if e.stderr:
            try:
                stderr_text = e.stderr.decode("utf-8", errors="replace")
                if should_sanitize_logs() and sanitize_mode != 'none':
                    stderr_text = sanitize_phi(stderr_text, hash_phi=hash_phi)
            except (AttributeError, UnicodeDecodeError):
                stderr_text = str(e.stderr)

        error_entry = {
            "timestamp": datetime.now().isoformat(),
            "command": sanitize_phi(query, hash_phi=hash_phi) if should_sanitize_logs() and sanitize_mode != 'none' else query,
            "error": "execution_failed",
            "return_code": e.returncode,
            "stderr": stderr_text
        }

        with open(fails_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(error_entry) + "\n")

        lines = ""

    except Exception as e:
        sanitize_mode = get_sanitize_mode()
        hash_phi = (sanitize_mode == 'hash')
        
        if should_sanitize_logs() and sanitize_mode != 'none':
            sanitized_query = sanitize_phi(query, hash_phi=hash_phi)
            logger.exception("Unexpected error executing command: %s...", sanitized_query[:100])
        else:
            logger.exception("Unexpected error executing command: %s...", query[:100])
        
        with open(fails_file, "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "timestamp": datetime.now().isoformat(),
                "command": sanitize_phi(query, hash_phi=hash_phi) if should_sanitize_logs() and sanitize_mode != 'none' else query,
                "error": "unexpected_error",
                "message": str(e),
                "exception_type": type(e).__name__
            }) + "\n")
        raise

    return lines
