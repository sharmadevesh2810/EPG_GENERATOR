import os
import csv
import html
import logging
import shutil
import itertools
from datetime import datetime, timedelta
from collections import defaultdict

# ==========================================
# CONFIGURATION PARAMETERS
# ==========================================
CONFIG = {
    # Directory and File Settings
    "INPUT_CSV": "epg_schedule.csv", 
    "OUTPUT_DIR": "Generated eventIS Files",
    "LOG_FILE": "EPG_Conversion_Log.txt",
    
    # Target languages for descriptors
    "LANGUAGES": ["eng", "hin", "tam", "mal", "tel", "ben", "kan"], 
    
    # ==========================================
    # GLOBAL SCHEDULING VARIABLES (WITH AUTO-UTC)
    # ==========================================
    # Type your LOCAL IST time here (e.g., 05:30 AM IST)
    "BASE_START_TIME_LOCAL": "2026-05-04 05:30:00", 
    
    # The script will automatically subtract this to make the XML strict UTC
    "LOCAL_TIMEZONE_OFFSET_HOURS": 5.5,             
    
    "DEFAULT_DURATION_MINUTES": 30,               
    "DEFAULT_EVENT_DESCRIPTION": "Standard scheduled broadcast.",
    "PLAYOUT_DURATION_DAYS": 3,                   
    
    # File Limit (0 = Generate ALL channels. Any other number limits output)
    "MAX_FILES_TO_GENERATE": 0, 
    
    # XML Descriptor Toggles
    "INCLUDE_DESCRIPTORS": {
        "SHORT_EVENT": True,
        "EXTENDED_EVENT": True,
        "PARENTAL_RATING": True,
        "CONTENT": True
    },
    
    # Mandatory eventIS/Stagis Variables
    "PARENTAL_COUNTRY_CODE": "IND",
    "FALLBACK_PARENTAL_RATING": "12",
    "FALLBACK_GENRE_ID": "6",       
    "CONTENT_NIBBLE_LEVEL_2": "0",  
    "USER_NIBBLE_1": "0",
    "USER_NIBBLE_2": "0"
}

# ==========================================
# LOGGING INITIALIZATION
# ==========================================
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)-7s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.FileHandler(CONFIG["LOG_FILE"], encoding='utf-8', mode='a'),
        logging.StreamHandler()
    ]
)

def build_eventis_xml(channel_name, events):
    """Constructs an eventIS/Stagis compliant XML string spanning the defined playout duration."""
    lines = []
    lines.append('<?xml version="1.0" encoding="utf-8"?>')
    lines.append('<DVB-EPG xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="1">')
    lines.append(f'  <Service id="{channel_name}">')
    
    event_counter = 0
    toggles = CONFIG["INCLUDE_DESCRIPTORS"]
    
    # Calculate the exact cutoff time (Start Time + X Days)
    target_end_time = events[0]["start"] + timedelta(days=CONFIG["PLAYOUT_DURATION_DAYS"])
    
    # The running clock for this specific channel
    current_start = events[0]["start"]
    
    # itertools.cycle will loop your CSV row infinitely until we hit the break condition
    for event in itertools.cycle(events):
        
        # Stop generating once the running clock hits our target end time
        if current_start >= target_end_time:
            break 
            
        current_stop = current_start + event["duration"]
        
        start_str = current_start.strftime("%Y-%m-%dT%H:%M:%SZ")
        stop_str = current_stop.strftime("%Y-%m-%dT%H:%M:%SZ")
        
        base_name = html.escape(event["title"])

        lines.append(f'    <Event id="{event_counter}" name="{base_name}" start="{start_str}" stop="{stop_str}" epgStart="{start_str}" epgStop="{stop_str}" serviceOffAir="false" scrambled="true">')
        
        if toggles.get("SHORT_EVENT", True):
            for lang in CONFIG["LANGUAGES"]:
                lines.append(f'      <ShortEventDescriptor languageCode="{lang}">')
                lines.append(f'        <EventName>{base_name}</EventName>')
                lines.append(f'      </ShortEventDescriptor>')
                
        if toggles.get("EXTENDED_EVENT", True):
            for lang in CONFIG["LANGUAGES"]:
                summary_val = html.escape(CONFIG["DEFAULT_EVENT_DESCRIPTION"])
                lines.append(f'      <ExtendedEventDescriptor languageCode="{lang}">')
                lines.append(f'        <Text>{summary_val}</Text>')
                lines.append(f'      </ExtendedEventDescriptor>')

        if toggles.get("PARENTAL_RATING", True):
            lines.append(f'      <ParentalRatingDescriptor countryCode="{CONFIG["PARENTAL_COUNTRY_CODE"]}" rating="{CONFIG["FALLBACK_PARENTAL_RATING"]}"/>')
        
        if toggles.get("CONTENT", True):
            lines.append(f'      <ContentDescriptor nibbleLevel1="{CONFIG["FALLBACK_GENRE_ID"]}" nibbleLevel2="{CONFIG["CONTENT_NIBBLE_LEVEL_2"]}" userNibble1="{CONFIG["USER_NIBBLE_1"]}" userNibble2="{CONFIG["USER_NIBBLE_2"]}" />')
        
        lines.append('    </Event>')
        
        # Advance the clock and counter for the next event in the cycle
        current_start = current_stop
        event_counter += 1
            
    lines.append('  </Service>')
    lines.append('</DVB-EPG>')
    
    return "\r\n".join(lines)

def main():
    logging.info("==================================================")
    logging.info("STARTING DYNAMIC CSV TO EPG GENERATION PROCESS")
    logging.info("==================================================")
    
    input_csv = CONFIG["INPUT_CSV"]
    output_dir = CONFIG["OUTPUT_DIR"]
    
    if not os.path.exists(input_csv):
        logging.error(f"FATAL: '{input_csv}' not found. Generating a template...")
        with open(input_csv, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            # --- FEATURE 2 ADDED: Header row generated in the template ---
            writer.writerow(["Channel_Name", "Event_1", "Event_2", "Event_3", "Event_4"])
            writer.writerow(["9XM", "Morning Hits", "Bollywood Top 10", "Evening Classics", "Night Vibes"])
        logging.info(f"-> Template '{input_csv}' generated. Open it, add your channels and events, and run again.")
        return

    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    channels_data = defaultdict(list)
    fail_count = 0
    total_events_scheduled = 0

    try:
        # 1. Parse the LOCAL time the user entered
        local_start_dt = datetime.strptime(CONFIG["BASE_START_TIME_LOCAL"], "%Y-%m-%d %H:%M:%S")
        
        # 2. AUTO-CONVERT to strict UTC by subtracting the offset (e.g., 5.5 hours)
        base_start_dt = local_start_dt - timedelta(hours=CONFIG["LOCAL_TIMEZONE_OFFSET_HOURS"])
        
        duration_delta = timedelta(minutes=CONFIG["DEFAULT_DURATION_MINUTES"])
    except ValueError as e:
        logging.error(f"FATAL: Invalid time format. Use YYYY-MM-DD HH:MM:SS. Error: {e}")
        return

    logging.info(f"Reading schedule from '{input_csv}'...")
    logging.info(f"-> Local TV Start Time : {local_start_dt}")
    logging.info(f"-> Converted UTC Time  : {base_start_dt} (Will be written to XML)")
    
    try:
        with open(input_csv, "r", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            for row_idx, row in enumerate(reader):
                if not row or not row[0].strip():
                    continue
                
                # --- FEATURE 2 ADDED: Skip the header row safely ---
                if row_idx == 0 and "channel" in row[0].lower():
                    continue
                    
                ch_name = row[0].strip()
                event_titles = [title.strip() for title in row[1:] if title.strip()]
                
                if not event_titles:
                    logging.warning(f"Row {row_idx + 1}: Skipped '{ch_name}' - No events provided.")
                    fail_count += 1
                    continue

                current_start = base_start_dt
                for title in event_titles:
                    channels_data[ch_name].append({
                        "start": current_start,
                        "duration": duration_delta,
                        "title": title
                    })
                    current_start += duration_delta
                    total_events_scheduled += 1

    except Exception as e:
        logging.error(f"FATAL: Could not parse CSV. Details: {e}")
        return

    logging.info(f"Extracted {total_events_scheduled} unique event templates across {len(channels_data)} channels.")
    logging.info("-" * 50)
    
    count_success = 0
    max_limit = CONFIG.get("MAX_FILES_TO_GENERATE", 0)
    
    # --- FEATURE 1 ADDED: Get the exact current date for the filenames ---
    execution_date_str = datetime.now().strftime("%Y-%m-%d")
    
    for channel_name, events in channels_data.items():
        
        if max_limit > 0 and count_success >= max_limit:
            logging.info(f"--> Reached configured limit of {max_limit} files. Stopping early.")
            break
            
        try:
            xml_output = build_eventis_xml(channel_name, events)
            safe_channel_name = channel_name.replace(' ', '_').replace('/', '-').replace('\\', '-')
            
            # --- FEATURE 1 ADDED: Injecting the date into the filename ---
            output_filepath = os.path.join(output_dir, f"eventIS_{safe_channel_name}_{execution_date_str}.xml")
            
            with open(output_filepath, "w", encoding="utf-8", newline="") as f:
                f.write(xml_output)
                
            logging.info(f"SUCCESS -> Generated payload for Service ID: '{channel_name}'.")
            count_success += 1
            
        except Exception as e:
            logging.error(f"FAILED: Could not generate XML for '{channel_name}'. Details: {e}")
        
    logging.info("-" * 50)
    try:
        # Also appending the date to the ZIP archive to keep your outputs organized!
        zip_filename = f"Generated_eventIS_Files_{execution_date_str}"
        shutil.make_archive(zip_filename, 'zip', output_dir)
        logging.info(f"Archive generated successfully: {zip_filename}.zip")
    except Exception as e:
        logging.error(f"FAILED: Archiving encountered an error. Details: {e}")
        
    logging.info("==================================================")
    logging.info("PROCESS EXECUTION SUMMARY")
    logging.info("==================================================")
    logging.info(f"Unique Channels in CSV    : {len(channels_data)}")
    logging.info(f"Total Files Converted     : {count_success}")
    if max_limit > 0:
        logging.info(f"File Limit Enforced       : {max_limit}")
    logging.info(f"Invalid Rows Skipped      : {fail_count}")
    logging.info(f"Target Duration           : {CONFIG['PLAYOUT_DURATION_DAYS']} Days")
    logging.info("==================================================")

if __name__ == "__main__":
    main()
