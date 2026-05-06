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
    "INPUT_CSV": "epg_editorial_realistic.csv", 
    "OUTPUT_DIR": "Generated eventIS Files",
    "LOG_FILE": "EPG_Conversion_Log.txt",
    
    # ==========================================
    # LANGUAGE MAPPING CONTROLS
    # ==========================================
    # 1. The expected order of translations inside your Excel cell (separated by commas)
    "CSV_LANGUAGE_ORDER": ["eng", "hin", "tam", "mal", "tel", "ben", "kan"],
    
    # 2. The actual tags to generate in the XML. 
    # (If you only want 3 outputs, change this to ["eng", "hin", "tam"])
    "LANGUAGES": ["eng", "hin", "tam", "mal", "tel", "ben", "kan"], 
    
    "BASE_START_TIME_LOCAL": "2026-05-04 05:30:00", 
    "LOCAL_TIMEZONE_OFFSET_HOURS": 5.5,             
    "DEFAULT_DURATION_MINUTES": 30,               
    "DEFAULT_EVENT_DESCRIPTION": "Standard scheduled broadcast.",
    "PLAYOUT_DURATION_DAYS": 3,                   
    "MAX_FILES_TO_GENERATE": 0, 
    
    "INCLUDE_DESCRIPTORS": {
        "SHORT_EVENT": True,
        "EXTENDED_EVENT": True,
        "PARENTAL_RATING": True,
        "CONTENT": True
    },
    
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
    """Constructs an eventIS/Stagis compliant XML string."""
    lines = []
    lines.append('<?xml version="1.0" encoding="utf-8"?>')
    lines.append('<DVB-EPG xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="1">')
    lines.append(f'  <Service id="{channel_name}">')
    
    event_counter = 0
    toggles = CONFIG["INCLUDE_DESCRIPTORS"]
    
    target_end_time = events[0]["start"] + timedelta(days=CONFIG["PLAYOUT_DURATION_DAYS"])
    current_start = events[0]["start"]
    
    for event in itertools.cycle(events):
        
        if current_start >= target_end_time:
            break 
            
        current_stop = current_start + event["duration"]
        
        start_str = current_start.strftime("%Y-%m-%dT%H:%M:%SZ")
        stop_str = current_stop.strftime("%Y-%m-%dT%H:%M:%SZ")
        
        # Use English for the base Event tag name, fallback to generic if missing
        base_name_eng = html.escape(event["translations"].get("eng", "Unknown Event"))

        lines.append(f'    <Event id="{event_counter}" name="{base_name_eng}" start="{start_str}" stop="{stop_str}" epgStart="{start_str}" epgStop="{stop_str}" serviceOffAir="false" scrambled="true">')
        
        if toggles.get("SHORT_EVENT", True):
            for lang in CONFIG["LANGUAGES"]:
                # Fetch the exact translation for this language, fallback to English if the user didn't type enough commas
                local_text = event["translations"].get(lang, base_name_eng)
                local_text_escaped = html.escape(local_text)
                
                lines.append(f'      <ShortEventDescriptor languageCode="{lang}">')
                lines.append(f'        <EventName>{local_text_escaped}</EventName>')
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
            writer.writerow(["Channel_Name", "Event_1", "Event_2", "Event_3", "Event_4"])
            
            # Generating a template to show exactly how you should format the cell
            sample_cell = "Morning Hit,सुबह का हिट,காலை ஹிட்,രാവിലെ ഹിറ്റ്,ఉదయం హిట్,সকালের হিট,ಬೆಳಗಿನ ಹಿಟ್"
            writer.writerow(["9XM", sample_cell, "Bollywood Top 10", "Evening Classics", "Night Vibes"])
        logging.info(f"-> Template '{input_csv}' generated. Open it, add your channels and events, and run again.")
        return

    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    channels_data = defaultdict(list)
    fail_count = 0
    total_events_scheduled = 0

    try:
        local_start_dt = datetime.strptime(CONFIG["BASE_START_TIME_LOCAL"], "%Y-%m-%d %H:%M:%S")
        base_start_dt = local_start_dt - timedelta(hours=CONFIG["LOCAL_TIMEZONE_OFFSET_HOURS"])
        duration_delta = timedelta(minutes=CONFIG["DEFAULT_DURATION_MINUTES"])
    except ValueError as e:
        logging.error(f"FATAL: Invalid time format. Use YYYY-MM-DD HH:MM:SS. Error: {e}")
        return

    logging.info(f"Reading schedule from '{input_csv}'...")
    
    try:
        with open(input_csv, "r", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            for row_idx, row in enumerate(reader):
                if not row or not row[0].strip():
                    continue
                
                # Skips the header row safely
                if row_idx == 0 and "channel" in row[0].lower():
                    continue
                    
                ch_name = row[0].strip()
                event_titles_raw = [title.strip() for title in row[1:] if title.strip()]
                
                if not event_titles_raw:
                    logging.warning(f"Row {row_idx + 1}: Skipped '{ch_name}' - No events provided.")
                    fail_count += 1
                    continue

                current_start = base_start_dt
                
                for raw_text in event_titles_raw:
                    
                    # --- NEW: PARSING THE COMMA-SEPARATED CELL ---
                    title_parts = [p.strip() for p in raw_text.split(',')]
                    event_translations = {}
                    
                    # Map the parts to the languages defined in CSV_LANGUAGE_ORDER
                    for i, lang_code in enumerate(CONFIG["CSV_LANGUAGE_ORDER"]):
                        if i < len(title_parts) and title_parts[i]:
                            event_translations[lang_code] = title_parts[i]
                        else:
                            # If a translation is missing, fallback to the English title
                            event_translations[lang_code] = title_parts[0] if title_parts else "Unknown Event"

                    channels_data[ch_name].append({
                        "start": current_start,
                        "duration": duration_delta,
                        "translations": event_translations # Storing the mapped dictionary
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
    execution_date_str = datetime.now().strftime("%Y-%m-%d")
    
    for channel_name, events in channels_data.items():
        
        if max_limit > 0 and count_success >= max_limit:
            logging.info(f"--> Reached configured limit of {max_limit} files. Stopping early.")
            break
            
        try:
            xml_output = build_eventis_xml(channel_name, events)
            safe_channel_name = channel_name.replace(' ', '_').replace('/', '-').replace('\\', '-')
            
            output_filepath = os.path.join(output_dir, f"eventIS_{safe_channel_name}_{execution_date_str}.xml")
            
            with open(output_filepath, "w", encoding="utf-8", newline="") as f:
                f.write(xml_output)
                
            logging.info(f"SUCCESS -> Generated payload for Service ID: '{channel_name}'.")
            count_success += 1
            
        except Exception as e:
            logging.error(f"FAILED: Could not generate XML for '{channel_name}'. Details: {e}")
        
    logging.info("-" * 50)
    try:
        zip_filename = f"Generated_eventIS_Files_{execution_date_str}"
        shutil.make_archive(zip_filename, 'zip', output_dir)
        logging.info(f"Archive generated successfully: {zip_filename}.zip")
    except Exception as e:
        logging.error(f"FAILED: Archiving encountered an error. Details: {e}")
        
    logging.info("==================================================")
    logging.info("PROCESS EXECUTION SUMMARY")
    logging.info("==================================================")
    logging.info(f"Total Files Converted     : {count_success}")
    logging.info("==================================================")

if __name__ == "__main__":
    main()
