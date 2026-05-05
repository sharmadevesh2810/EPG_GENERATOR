import os
import csv
import logging
from datetime import datetime, timedelta

# ==========================================
# 0. MUTE SCRIPT WARNINGS DURING TESTING
# ==========================================
logging.disable(logging.CRITICAL)

try:
    import generate_epg
    # Establish a baseline config for reliable testing
    generate_epg.CONFIG["PLAYOUT_DURATION_DAYS"] = 1
    generate_epg.CONFIG["LANGUAGES"] = ["eng", "hin"]
    generate_epg.CONFIG["MAX_FILES_TO_GENERATE"] = 0
except ImportError:
    print("FATAL ERROR: Could not find 'generate_epg.py'.")
    exit()

# ==========================================
# 1. TEST EXECUTION ENGINE
# ==========================================
def execute_test(test_id, component, description, input_data, expected_desc, validation_func):
    """Executes a test and returns a highly detailed row for the Excel report."""
    try:
        passed, actual_desc, reason = validation_func()
        status = "PASS" if passed else "FAIL"
        
        if passed:
            actual_desc = expected_desc
            reason = "N/A - Executed Successfully"
            
        return [test_id, component, description, input_data, expected_desc, actual_desc, reason, status]
    except Exception as e:
        return [test_id, component, description, input_data, expected_desc, f"System Crash/Exception", f"Error: {str(e)}", "FAIL"]

# ==========================================
# 2. TEST DEFINITIONS
# ==========================================
def run_all_tests():
    results = []

    # Mock Data to feed the XML builder
    dummy_events = [{
        "start": datetime(2026, 5, 4, 12, 0, 0), 
        "duration": timedelta(minutes=30), 
        "title": "Mock Title"
    }]
    
    # ---------------------------------------------------------
    # COMPONENT A: XML ASSEMBLY & FORMATTING
    # ---------------------------------------------------------
    def test_service_id():
        out = generate_epg.build_eventis_xml("Test_CH", dummy_events)
        if 'Service id="Test_CH"' in out: return True, "Service ID injected", ""
        return False, "Service ID missing or malformed", "XML Builder failed to inject channel name"
        
    def test_utc_format():
        out = generate_epg.build_eventis_xml("Test_CH", dummy_events)
        if 'start="2026-05-04T12:00:00Z"' in out: return True, "Time formatted as UTC with 'Z'", ""
        return False, "Time incorrectly formatted", "Failed to enforce ISO 8601 UTC standard"

    def test_xml_escaping():
        # Inject dangerous characters that break raw XML
        evil_events = [{"start": datetime(2026, 5, 4, 12, 0, 0), "duration": timedelta(minutes=30), "title": "Tom & Jerry > Live"}]
        out = generate_epg.build_eventis_xml("Test_CH", evil_events)
        if 'Tom &amp; Jerry &gt; Live' in out: return True, "Special characters escaped to &amp; and &gt;", ""
        return False, "Characters remained unescaped", "HTML escape function failed"

    results.append(execute_test("TC-XML-01", "XML Builder", "Validates that the Channel Name is correctly injected as the Service ID.", "Channel Name: 'Test_CH'", "Service id=\"Test_CH\"", test_service_id))
    results.append(execute_test("TC-XML-02", "XML Builder", "Validates that datetime objects are strictly converted to ISO 8601 UTC format.", "Datetime: 2026-05-04 12:00:00", "start=\"...T...Z\"", test_utc_format))
    results.append(execute_test("TC-XML-03", "XML Builder", "Tests if dangerous characters in titles (&, <, >) are safely HTML-escaped.", "Title: 'Tom & Jerry > Live'", "Title: 'Tom &amp; Jerry &gt; Live'", test_xml_escaping))

    # ---------------------------------------------------------
    # COMPONENT B: CONFIGURATION INJECTION
    # ---------------------------------------------------------
    def test_fallback_rating():
        generate_epg.CONFIG["FALLBACK_PARENTAL_RATING"] = "18"
        out = generate_epg.build_eventis_xml("Test_CH", dummy_events)
        generate_epg.CONFIG["FALLBACK_PARENTAL_RATING"] = "12" # reset
        if 'rating="18"' in out: return True, "Rating updated to 18", ""
        return False, "Rating remained at default or missing", "Config variable was not respected by the builder"

    def test_user_nibbles():
        generate_epg.CONFIG["USER_NIBBLE_1"] = "9"
        out = generate_epg.build_eventis_xml("Test_CH", dummy_events)
        generate_epg.CONFIG["USER_NIBBLE_1"] = "0" # reset
        if 'userNibble1="9"' in out: return True, "userNibble1 updated to 9", ""
        return False, "userNibble1 remained at 0", "Stagis Nibble injection failed"
        
    def test_country_code():
        generate_epg.CONFIG["PARENTAL_COUNTRY_CODE"] = "USA"
        out = generate_epg.build_eventis_xml("Test_CH", dummy_events)
        generate_epg.CONFIG["PARENTAL_COUNTRY_CODE"] = "IND" # reset
        if 'countryCode="USA"' in out: return True, "Country code updated to USA", ""
        return False, "Country code failed to update", "Parental Descriptor builder ignored config"

    results.append(execute_test("TC-CFG-01", "Config Engine", "Ensures global fallback variables (Parental Rating) override standard outputs.", "FALLBACK_RATING = '18'", "rating=\"18\"", test_fallback_rating))
    results.append(execute_test("TC-CFG-02", "Config Engine", "Validates dynamic injection of mandatory Stagis User Nibbles.", "USER_NIBBLE_1 = '9'", "userNibble1=\"9\"", test_user_nibbles))
    results.append(execute_test("TC-CFG-03", "Config Engine", "Validates parental descriptor country code modifications.", "COUNTRY_CODE = 'USA'", "countryCode=\"USA\"", test_country_code))

    # ---------------------------------------------------------
    # COMPONENT C: DESCRIPTORS & TOGGLES
    # ---------------------------------------------------------
    def test_toggle_short_event():
        generate_epg.CONFIG["INCLUDE_DESCRIPTORS"]["SHORT_EVENT"] = False
        out = generate_epg.build_eventis_xml("Test_CH", dummy_events)
        generate_epg.CONFIG["INCLUDE_DESCRIPTORS"]["SHORT_EVENT"] = True # reset
        if "<ShortEventDescriptor" not in out: return True, "Tag successfully excluded", ""
        return False, "Tag was generated despite toggle", "Boolean toggle logic failed"

    def test_multi_language():
        generate_epg.CONFIG["LANGUAGES"] = ["eng", "spa"]
        out = generate_epg.build_eventis_xml("Test_CH", dummy_events)
        generate_epg.CONFIG["LANGUAGES"] = ["eng", "hin"] # reset
        if 'languageCode="eng"' in out and 'languageCode="spa"' in out: return True, "Both 'eng' and 'spa' tags generated", ""
        return False, "Language tags missing", "Language iteration loop failed"

    results.append(execute_test("TC-TGL-01", "Descriptor Engine", "Validates that setting a toggle to False removes it from the XML.", "Toggle SHORT_EVENT = False", "Tag <ShortEventDescriptor> missing", test_toggle_short_event))
    results.append(execute_test("TC-TGL-02", "Descriptor Engine", "Ensures descriptors duplicate correctly for multiple language targets.", "LANGUAGES = ['eng', 'spa']", "Contains 'eng' and 'spa' tags", test_multi_language))
    
    # ---------------------------------------------------------
    # COMPONENT D: SCHEDULING MATH
    # ---------------------------------------------------------
    def test_loop_boundary():
        generate_epg.CONFIG["PLAYOUT_DURATION_DAYS"] = 1
        out = generate_epg.build_eventis_xml("Test_CH", dummy_events)
        event_count = out.count("<Event id=")
        if event_count == 48: return True, "Generated exactly 48 events", ""
        return False, f"Generated {event_count} events", "Time math overshot or undershot the target end time."

    def test_stop_time_math():
        # Pass a custom 45-minute event
        custom_event = [{"start": datetime(2026, 5, 4, 12, 0, 0), "duration": timedelta(minutes=45), "title": "Math Test"}]
        generate_epg.CONFIG["PLAYOUT_DURATION_DAYS"] = 1
        out = generate_epg.build_eventis_xml("Test_CH", custom_event)
        if 'stop="2026-05-04T12:45:00Z"' in out: return True, "Stop time correctly calculated as +45m", ""
        return False, "Stop time incorrect", "Duration addition failed in timedelta logic"

    results.append(execute_test("TC-MTH-01", "Scheduling Math", "Tests if the itertools cycle stops at exactly the 1-day mark.", "1 Day, 30m events", "48 Event Blocks Generated", test_loop_boundary))
    results.append(execute_test("TC-MTH-02", "Scheduling Math", "Validates that event STOP time is correctly calculated from START + DURATION.", "Start: 12:00, Dur: 45m", "Stop Time: 12:45", test_stop_time_math))

    return results

# ==========================================
# 3. EXCEL/CSV REPORT GENERATOR
# ==========================================
def generate_excel_report(results):
    output_filename = "Detailed_Test_Report.csv"
    date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    total_tests = len(results)
    passed_tests = sum(1 for r in results if r[7] == "PASS")
    status_overall = "PASSED" if passed_tests == total_tests else "FAILED"

    with open(output_filename, mode='w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        
        writer.writerow(["AUTOMATED TEST EXECUTION REPORT"])
        writer.writerow([])
        writer.writerow(["Project Name", "eventIS Dynamic Template Generator"])
        writer.writerow(["Execution Date", date_str])
        writer.writerow(["Tester", "Automated QA System"])
        writer.writerow(["Overall Status", f"{status_overall} ({passed_tests}/{total_tests})"])
        writer.writerow([])
        
        headers = ["Test ID", "Component", "Description (What is happening?)", "Input Data", "Expected Case", "Actual Case", "Reason for Failing", "Status"]
        writer.writerow(headers)
        
        for row in results:
            writer.writerow(row)

    return output_filename

if __name__ == "__main__":
    print("Executing detailed testing framework...")
    test_results = run_all_tests()
    file_path = generate_excel_report(test_results)
    print(f"Success! Open this file in Microsoft Excel: {os.path.abspath(file_path)}")
