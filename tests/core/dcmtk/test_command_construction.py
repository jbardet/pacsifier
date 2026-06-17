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

"""Tests that assert the *command strings* built by the DCMTK wrappers.

These lock in the exact movescu/findscu/storescu/echoscu invocations so that a
silently-dropped flag (e.g. the move-destination ``-aem``, the output ``-od``,
or the wrong retrieve level) is caught by the test suite rather than only in
production. ``run`` is monkeypatched so no external DCMTK process is executed.
"""

import pytest

from pacsifier.core.dcmtk import commands


@pytest.fixture
def captured(monkeypatch):
    """Capture the query string passed to commands.run without executing it."""
    box = {}

    def fake_run(query, log_dir=".", *args, **kwargs):
        box["query"] = query
        return ""

    monkeypatch.setattr(commands, "run", fake_run)
    return box


def test_echo_builds_echoscu(captured):
    commands.echo(server_address="10.0.0.1", port=104, server_aet="SRV", aet="MYAET")
    q = captured["query"]
    assert q.startswith("echoscu ")
    assert '-aec "SRV"' in q
    assert '-aet "MYAET"' in q
    assert q.rstrip().endswith("10.0.0.1 104")


def test_find_builds_expected_keys(captured):
    commands.find(
        "MYAET",
        server_address="10.0.0.1",
        server_aet="SRV",
        port=104,
        patient_id="PAT1",
        study_uid="1.2.3",
        series_instance_uid="1.2.4",
    )
    q = captured["query"]
    assert q.startswith("findscu ")
    assert "-aec SRV" in q and "-aet MYAET" in q
    assert "QueryRetrieveLevel=SERIES" in q
    assert "-k 0010,0020=PAT1" in q
    assert "0020,000d=1.2.3" in q
    assert "0020,000e=1.2.4" in q


def test_get_includes_move_destination_output_dir_and_port(captured):
    commands.get(
        "MYAET",
        "20200101",
        server_address="10.0.0.1",
        server_aet="SRV",
        port=104,
        patient_id="PAT1",
        study_instance_uid="1.2.3",
        series_instance_uid="1.2.4",
        move_port=4006,
        output_dir="/out",
    )
    q = captured["query"]
    assert q.startswith("movescu ")
    assert '-aem "MYAET"' in q
    assert "--port 4006" in q
    assert "-od /out" in q
    assert "0010,0020=PAT1" in q
    assert "0008,0020=20200101" in q


def test_move_remote_includes_move_destination_aet(captured):
    commands.move_remote(
        "MYAET",
        "20200101",
        server_address="10.0.0.1",
        server_aet="SRV",
        port=104,
        patient_id="PAT1",
        study_instance_uid="1.2.3",
        series_instance_uid="1.2.4",
        move_aet="DEST",
    )
    q = captured["query"]
    assert q.startswith("movescu ")
    # Regression guard: the C-MOVE must always carry a move destination (-aem),
    # otherwise the SCP has nowhere to send the data.
    assert '-aem "DEST"' in q
    assert "--patient" in q
    assert "0010,0020=PAT1" in q
    assert "0020,000d=1.2.3" in q
    assert "0020,000e=1.2.4" in q


def test_upload_builds_storescu_scan_directories(captured):
    commands.upload(
        "MYAET",
        "/data/series",
        server_address="10.0.0.1",
        server_aet="SRV",
        port=4242,
    )
    q = captured["query"]
    assert q.startswith("storescu ")
    assert '-aet "MYAET"' in q
    assert '-aec "SRV"' in q
    assert "--scan-directories /data/series" in q
