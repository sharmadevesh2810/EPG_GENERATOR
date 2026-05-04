import os
import csv
import tempfile
import logging
from datetime import datetime, timedelta
import xml.etree.ElementTree as ET

# ==========================================
# 0. MUTE SCRIPT WARNINGS DURING TESTING
# ==========================================
logging.disable(logging.CRITICAL)

# ==========================================
# 1. IMPORT TARGET FUNCTIONS FROM MAIN SCRIPT
# ==========================================
try:
    import generate_epg
    generate_epg.CONFIG["PLAYOUT_DURATION_DAYS"] = 1
    generate_epg.CONFIG["LANGUAGES"] = ["eng", "hin"]
except ImportError:
    print("FATAL ERROR: Could not find 'generate_epg.py'. Ensure both files are in the same folder.")
    exit()

# ==========================================
# 2. TEST DEFINITIONS & EXECUTION ENGINE
# ==========================================
def execute_test(expected_condition):
    try:
        return "PASS" if expected_condition() else "FAIL"
    except Exception:
        return "FAIL"

def run_all_tests():
    results = {
        "COMPONENT_A": [], "COMPONENT_B": [], "COMPONENT_C": [],
        "COMPONENT_D": [], "COMPONENT_E": [],
        "TOTAL_TESTS": 0, "TOTAL_PASSED": 0
    }

    # --- COMPONENT A: UTC Math ---
    utc_tests = [
        ("TC-UTC-01", "Parse positive offset", '"+05:30"', lambda: generate_epg.get_utc_offset_delta("+05:30") == timedelta(hours=5, minutes=30)),
        ("TC-UTC-02", "Parse negative offset", '"-04:00"', lambda: generate_epg.get_utc_offset_delta("-04:00") == timedelta(hours=-4)),
        ("TC-UTC-03", "Parse Zulu time (Z)", '"Z"', lambda: generate_epg.get_utc_offset_delta("Z") == timedelta(0)),
        ("TC-UTC-04", "Handle empty string", '""', lambda: generate_epg.get_utc_offset_delta("") == timedelta(0)),
        ("TC-UTC-05", "Handle malformed data", '"InvalidString"', lambda: generate_epg.get_utc_offset_delta("InvalidString") == timedelta(0))
    ]
    for t_id, desc, inp, cond in utc_tests:
        stat = execute_test(cond)
        results["COMPONENT_A"].append((t_id, desc, inp, stat))
        results["TOTAL_TESTS"] += 1; results["TOTAL_PASSED"] += (1 if stat == "PASS" else 0)

    # --- COMPONENT B: XML Namespaces ---
    def check_nms():
        tree = ET.ElementTree(ET.fromstring('<root xmlns="http://test.com/namespace"><child>Test</child></root>'))
        return '}' not in generate_epg.remove_namespaces(tree).getroot().tag
    
    nms_tests = [
        ("TC-NMS-01", "Strip valid namespace", "<root xmlns=..>", check_nms),
        ("TC-NMS-02", "Process XML w/o namespace", "<root>", lambda: generate_epg.remove_namespaces(ET.ElementTree(ET.fromstring('<root></root>'))).getroot().tag == 'root')
    ]
    for t_id, desc, inp, cond in nms_tests:
        stat = execute_test(cond)
        results["COMPONENT_B"].append((t_id, desc, inp, stat))
        results["TOTAL_TESTS"] += 1; results["TOTAL_PASSED"] += (1 if stat == "PASS" else 0)

    # --- COMPONENT C: XML Builder ---
    dummy_events = [{"start": datetime(2026, 5, 4, 12, 0, 0), "duration": timedelta(minutes=30), "translations": {"eng": {"title": "Mock Title", "summary": "Mock"}}, "genre_id": "6", "parental_rating": "12"}]
    test_xml = generate_epg.build_eventis_xml("Test_CH", dummy_events)
    
    bld_tests = [
        ("TC-BLD-01", "Inject Service ID", "dummy_events", lambda: 'Service id="Test_CH"' in test_xml),
        ("TC-BLD-02", "Format UTC Start Time", "dummy_events", lambda: 'start="2026-05-04T12:00:00Z"' in test_xml),
        ("TC-BLD-03", "Map Translation Titles", "dummy_events", lambda: '<EventName>Mock Title</EventName>' in test_xml)
    ]
    for t_id, desc, inp, cond in bld_tests:
        stat = execute_test(cond)
        results["COMPONENT_C"].append((t_id, desc, inp, stat))
        results["TOTAL_TESTS"] += 1; results["TOTAL_PASSED"] += (1 if stat == "PASS" else 0)

    # --- COMPONENT D: Parsing Engine ---
    def test_parser(xml_str, expect_valid):
        with tempfile.NamedTemporaryFile(delete=False, suffix=".xml") as tmp:
            tmp.write(xml_str.encode('utf-8'))
            tmp_path = tmp.name
        params, events = generate_epg.parse_tata_play_file(tmp_path)
        os.remove(tmp_path)
        return (params is not None) if expect_valid else (params is None)

    prs_tests = [
        ("TC-PRS-01", "Parse valid channel tag", "Temp_Valid.xml", lambda: test_parser('<?xml version="1.0"?><Message><CaRequestParameter><parameterValue>9XM_Test</parameterValue></CaRequestParameter></Message>', True)),
        ("TC-PRS-02", "Handle corrupted XML safely", "Temp_Broken.xml", lambda: test_parser('<Message><UnclosedTag></Message>', False))
    ]
    for t_id, desc, inp, cond in prs_tests:
        stat = execute_test(cond)
        results["COMPONENT_D"].append((t_id, desc, inp, stat))
        results["TOTAL_TESTS"] += 1; results["TOTAL_PASSED"] += (1 if stat == "PASS" else 0)

    # --- COMPONENT E: Config Toggles ---
    def test_toggle(key, tag_name):
        orig = generate_epg.CONFIG["INCLUDE_DESCRIPTORS"][key]
        generate_epg.CONFIG["INCLUDE_DESCRIPTORS"][key] = False
        out = generate_epg.build_eventis_xml("Test", dummy_events)
        generate_epg.CONFIG["INCLUDE_DESCRIPTORS"][key] = orig
        return tag_name not in out

    cfg_tests = [
        ("TC-CFG-01", "Toggle ShortEvent OFF", "False", lambda: test_toggle("SHORT_EVENT", "<ShortEventDescriptor")),
        ("TC-CFG-02", "Toggle ExtEvent OFF", "False", lambda: test_toggle("EXTENDED_EVENT", "<ExtendedEventDescriptor")),
        ("TC-CFG-03", "Toggle Parental OFF", "False", lambda: test_toggle("PARENTAL_RATING", "<ParentalRatingDescriptor")),
        ("TC-CFG-04", "Toggle Content OFF", "False", lambda: test_toggle("CONTENT", "<ContentDescriptor"))
    ]
    for t_id, desc, inp, cond in cfg_tests:
        stat = execute_test(cond)
        results["COMPONENT_E"].append((t_id, desc, inp, stat))
        results["TOTAL_TESTS"] += 1; results["TOTAL_PASSED"] += (1 if stat == "PASS" else 0)

    return results

# ==========================================
# 3. EXCEL/CSV EXPORT GENERATION
# ==========================================
def generate_excel_report(results):
    output_filename = "Test_Execution_Report.csv"
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    passed = results["TOTAL_PASSED"]
    total = results["TOTAL_TESTS"]
    status_overall = "PASSED" if passed == total else "FAILED"

    with open(output_filename, mode='w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        
        # Header Info
        writer.writerow(["TEST EXECUTION REPORT"])
        writer.writerow([])
        writer.writerow(["Project Name", "eventIS EPG Converter"])
        writer.writerow(["Execution Date", date_str])
        writer.writerow(["Tester", "Automated System"])
        writer.writerow(["Overall Status", f"{status_overall} ({passed}/{total})"])
        writer.writerow([])
        
        # Table Headers
        writer.writerow(["Test ID", "Component Evaluated", "Test Description", "Input Data", "Execution Status"])
        
        # Write Data Rows
        for t_id, desc, inp, stat in results["COMPONENT_A"]:
            writer.writerow([t_id, "get_utc_offset_delta", desc, inp, stat])
            
        for t_id, desc, inp, stat in results["COMPONENT_B"]:
            writer.writerow([t_id, "remove_namespaces", desc, inp, stat])
            
        for t_id, desc, inp, stat in results["COMPONENT_C"]:
            writer.writerow([t_id, "build_eventis_xml", desc, inp, stat])
            
        for t_id, desc, inp, stat in results["COMPONENT_D"]:
            writer.writerow([t_id, "parse_tata_play_file", desc, inp, stat])
            
        for t_id, desc, inp, stat in results["COMPONENT_E"]:
            writer.writerow([t_id, "Configuration Builder", desc, inp, stat])

        # Footer / Defect Log
        writer.writerow([])
        writer.writerow(["DEFECT LOG"])
        if passed == total:
            writer.writerow(["No defects or unhandled exceptions were encountered. Ready for production."])
        else:
            writer.writerow([f"WARNING: {total - passed} defect(s) detected. Please review."])

    return output_filename

if __name__ == "__main__":
    print("Executing tests and generating Excel report...")
    test_results = run_all_tests()
    file_path = generate_excel_report(test_results)
    print(f"Success! Open this file in Microsoft Excel: {os.path.abspath(file_path)}")
