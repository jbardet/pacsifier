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

"""Additional edge-case coverage for pacsifier.core.sanity_checks."""

import pytest

from pacsifier.core import sanity_checks as sc


def _valid_config():
    return {
        "server_address": "127.0.0.1",
        "port": 104,
        "server_AET": "SRV",
        "AET": "ME",
        "move_AET": "DEST",
        "move_port": 4006,
        "batch_size": 10,
        "batch_wait_time": 1.0,
    }


@pytest.mark.parametrize("date", ["20200101", "19000101", ""])
def test_check_date_accepts_valid(date):
    sc.check_date(date)


@pytest.mark.parametrize(
    "date",
    ["2020010", "202001011", "abcd0101", "18991231", "20201301", "20200132", "20200100"],
)
def test_check_date_rejects_invalid(date):
    with pytest.raises(ValueError):
        sc.check_date(date)


def test_check_date_range_accepts_valid():
    sc.check_date_range("")
    sc.check_date_range("20200101")
    sc.check_date_range("20150201-20160201")


@pytest.mark.parametrize("rng", ["20150201_20160201", "2015"])
def test_check_date_range_rejects_invalid(rng):
    with pytest.raises(ValueError):
        sc.check_date_range(rng)


def test_check_query_attributes_rejects_star_and_empty():
    with pytest.raises(ValueError):
        sc.check_query_attributes({"PatientID": "*"})
    with pytest.raises(ValueError):
        sc.check_query_attributes({"PatientID": "", "StudyDate": ""})
    # a non-empty, non-star line is accepted
    sc.check_query_attributes({"PatientID": "PAT1", "StudyDate": ""})


def test_check_config_parameters_accepts_minimal_valid():
    sc.check_config_parameters(_valid_config())


def test_check_config_parameters_rejects_missing_required_key():
    cfg = _valid_config()
    del cfg["move_AET"]
    with pytest.raises(ValueError):
        sc.check_config_parameters(cfg)


@pytest.mark.parametrize("port", [0, 70000])
def test_check_config_parameters_rejects_out_of_range_port(port):
    cfg = _valid_config()
    cfg["port"] = port
    with pytest.raises(ValueError):
        sc.check_config_parameters(cfg)


def test_check_query_retrieval_level():
    for level in ["SERIES", "STUDY", "PATIENT", "IMAGE"]:
        sc.check_query_retrieval_level(level)
    with pytest.raises(ValueError):
        sc.check_query_retrieval_level("FRAME")
