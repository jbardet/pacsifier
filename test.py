from pynetdicom import AE, evt, AllStoragePresentationContexts, debug_logger
from pynetdicom.sop_class import PatientRootQueryRetrieveInformationModelMove
from pydicom.dataset import Dataset
import os

# Enable debug logging (equivalent to -ll debug)
debug_logger()

# Parameters matching your DCMTK command:
server_ip = "155.105.3.105"
server_port = 104
calling_aet = "csps1FIR"  # -aec
called_aet = "VM_PACSMAN_AW"  # -aem
move_port = 104  # --port
output_dir = output_dir_quoted  # -od

# Ensure output directory exists
os.makedirs(output_dir, exist_ok=True)

# Handler for incoming C-STORE requests (saves files to -od directory)
def handle_store(event):
    ds = event.dataset
    ds.file_meta = event.file_meta
    filename = os.path.join(output_dir, f"{ds.SOPInstanceUID}.dcm")
    ds.save_as(filename, write_like_original=False)
    return 0x0000

# Initialize AE with calling AE title (-aec)
ae = AE(ae_title=calling_aet)

# Add requested context for C-MOVE
ae.add_requested_context(PatientRootQueryRetrieveInformationModelMove)

# Add supported contexts for receiving images
ae.supported_contexts = AllStoragePresentationContexts

# Start SCP server to listen on --port (equivalent to --port 104)
handlers = [(evt.EVT_C_STORE, handle_store)]
scp = ae.start_server(("", move_port), evt_handlers=handlers, block=False)

try:
    # Create query dataset (equivalent to -k and --key parameters)
    ds = Dataset()
    ds.QueryRetrieveLevel = "PATIENT"  # -k 0008,0052="PATIENT" --patient
    ds.PatientID = patient_id  # --key 0010,0020
    ds.StudyInstanceUID = study_instance_uid  # --key 0020,000d
    ds.SeriesInstanceUID = series_instance_uid  # --key 0020,000e
    ds.StudyDate = study_date  # --key 0008,0020
    
    # Associate with remote server (155.105.3.105 104 -aem VM_PACSMAN_AW)
    assoc = ae.associate(server_ip, server_port, ae_title=called_aet)
    
    if assoc.is_established:
        # Send C-MOVE request (move_aet should be the destination AE title)
        responses = assoc.send_c_move(
            ds,
            move_aet=called_aet,  # Files will be sent to this AE title
            query_model=PatientRootQueryRetrieveInformationModelMove
        )
        
        # Process responses
        for (status, identifier) in responses:
            if status:
                if status.Status in (0x0000, 0xFF00):
                    # Success
                    pass
                else:
                    # Error
                    pass
        
        assoc.release()
    else:
        # Association failed
        pass
finally:
    scp.shutdown()



# result = get(
#     client_aet,
#     query_attributes["StudyDate"],  # serie["StudyDate"],
#     server_address=pacs_server,
#     server_aet=server_aet,
#     port=port,
#     patient_id=query_attributes["PatientID"],  # serie["PatientID"],
#     study_instance_uid=serie["StudyInstanceUID"],
#     series_instance_uid=serie["SeriesInstanceUID"],
#     move_port=move_port,
#     output_dir=patient_serie_output_dir,
#     log_dir=os.path.join(output_dir, "logs"),
#     command_file=command_file,
# ) 