"""The report header of a Temporal-only row.

Intent: a row of the harness records preset `harness` and no node shape, because it has no preset
file, and a fixed load, and the report passes the contract.
"""

import json

from dsy_characterize.nodesize.rows import ROWS
from dsy_characterize.nodesize.run import host_report_base


def test_a_harness_row_records_preset_harness_and_a_fixed_load(tmp_path, check_baseline):
    # host_report_base is a report of the host with no run behind it, built by to_report.
    header = host_report_base(ROWS[0]).header
    assert header.preset == "harness"
    assert (header.preset_hash, header.nodes) == (None, [])
    assert (header.load.mode, header.load.profile) == ("fixed", "in-flight-100")

    path = tmp_path / "report.json"
    path.write_text(json.dumps(host_report_base(ROWS[0]).to_json_data()))
    checked = check_baseline(path, "report")
    assert checked.returncode == 0, checked.stdout + checked.stderr
