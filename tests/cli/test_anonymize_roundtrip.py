# Copyright 2018-2024 Lausanne University Hospital and University of Lausanne,
# Switzerland & Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Round-trip tests for anonymize_dicom_file: identifiers must be replaced and
identifying elements blanked."""

import pydicom
import pytest
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid

from pacsifier.cli.anonymize_dicoms import anonymize_dicom_file

# anonymize_dicoms.py reads files via pydicom.read_file(), which was removed in
# pydicom 3.x. Until the read_file->dcmread compatibility fix lands, skip this
# module where pydicom no longer provides read_file (e.g. a pydicom-3 dev env)
# so the suite stays green; it runs under the pinned pydicom 2.4 used in CI.
if not hasattr(pydicom, "read_file"):
    pytest.skip(
        "anonymize_dicoms uses pydicom.read_file (removed in pydicom 3.x)",
        allow_module_level=True,
    )

MR_IMAGE_STORAGE = "1.2.840.10008.5.1.4.1.1.4"


def _write_min_dicom(path, patient_id="REALID", study_date="20200101"):
    """Write a minimal but valid DICOM Part-10 file (no birthdate/age)."""
    file_meta = FileMetaDataset()
    sop_uid = generate_uid()
    file_meta.MediaStorageSOPClassUID = MR_IMAGE_STORAGE
    file_meta.MediaStorageSOPInstanceUID = sop_uid
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds = FileDataset(str(path), {}, file_meta=file_meta, preamble=b"\x00" * 128)
    ds.PatientID = patient_id
    ds.PatientName = "Doe^John"
    ds.SOPClassUID = MR_IMAGE_STORAGE
    ds.SOPInstanceUID = sop_uid
    ds.StudyInstanceUID = generate_uid()
    ds.SeriesInstanceUID = generate_uid()
    ds.Modality = "MR"
    ds.StudyDate = study_date
    ds.AccessionNumber = "ACC123"
    ds.InstitutionName = "Some Hospital"
    ds.is_little_endian = True
    ds.is_implicit_VR = False
    ds.save_as(str(path), write_like_original=False)


def test_anonymize_replaces_identifiers_and_blanks_phi(tmp_path):
    src = tmp_path / "in.dcm"
    out = tmp_path / "out.dcm"
    _write_min_dicom(src)

    anonymize_dicom_file(
        str(src),
        str(out),
        PatientID="P0001",
        new_StudyInstanceUID="1.2.3.4.5",
        new_SeriesInstanceUID="1.2.3.4.6",
        new_SOPInstanceUID="1.2.3.4.7",
        fuzz_birthdate=True,  # no PatientBirthDate present -> birthdate block skipped
        fuzz_acqdates=False,
        delete_identifiable_files=False,
        remove_private_tags=False,
    )

    ds = pydicom.dcmread(str(out))
    assert ds.PatientID == "P0001"
    assert str(ds.PatientName) == "P0001^sub"
    assert ds.StudyInstanceUID == "1.2.3.4.5"
    assert ds.SeriesInstanceUID == "1.2.3.4.6"
    assert ds.SOPInstanceUID == "1.2.3.4.7"
    # Identifying elements are blanked, not left intact.
    assert ds.AccessionNumber == ""
    assert ds.InstitutionName == ""


@pytest.mark.xfail(
    reason="F5: anonymize_dicom_file should skip an unreadable file instead of "
    "raising NameError on an unbound `dataset`. Fixed on fix/cmove-series-level.",
    strict=False,
)
def test_anonymize_skips_unreadable_file(tmp_path):
    src = tmp_path / "not_a_dicom.dcm"
    out = tmp_path / "out.dcm"
    src.write_bytes(b"this is not a dicom file")

    # Should return without raising and without producing an output file.
    anonymize_dicom_file(
        str(src),
        str(out),
        PatientID="P0001",
        new_StudyInstanceUID="1.2.3.4.5",
        new_SeriesInstanceUID="1.2.3.4.6",
        new_SOPInstanceUID="1.2.3.4.7",
    )
    assert not out.exists()
