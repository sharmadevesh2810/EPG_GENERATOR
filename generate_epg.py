import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
import html
import os
import glob
import shutil
import logging
import csv 

# ==========================================
# CONFIGURATION PARAMETERS
# ==========================================
CONFIG = {
    # Directory and File Settings
    "INPUT_DIR": "TPlay EPG Files", 
    "OUTPUT_DIR": "Generated eventIS Files",
    "LOG_FILE": "EPG_Conversion_Log.txt",
    
    # Channel Filter Settings
    "USE_CHANNEL_FILTER": True,
    "CHANNEL_FILTER_CSV": "allowed_channels.csv",
    "CSV_HAS_HEADER": True, 
    
    # Localization
    "LANGUAGES": ["eng", "hin", "tam", "mal", "tel", "ben", "kan"], 
    
    # Playout Generation Settings
    "PLAYOUT_DURATION_DAYS": 1,
    
    # XML Descriptor Toggles (Set to False to bypass generation of specific tags)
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

def remove_namespaces(tree):
    """Strips namespace prefixes from XML tags for easier parsing."""
    for el in tree.iter():
        if '}' in el.tag:
            el.tag = el.tag.split('}', 1)[1]
    return tree

def get_utc_offset_delta(offset_str):
    """Converts a UTC offset string (e.g., '+05:30') into a timedelta object."""
    if not offset_str or offset_str.lower() == 'z':
        return timedelta(0)
    try:
        sign = 1 if offset_str[0] == '+' else -1
        hours, minutes = map(int, offset_str[1:].split(':'))
        return timedelta(hours=hours, minutes=minutes) * sign
    except Exception as e:
        logging.warning(f"Failed to parse UTC offset '{offset_str}', defaulting to +00:00. Error: {e}")
        return timedelta(0)

def parse_tata_play_file(filepath):
    """
    Parses the source XML file to extract the channel name and scheduling events.
    Returns a tuple containing the channel name and a list of event dictionaries.
    """
    filename = os.path.basename(filepath)
    try:
        tree = ET.parse(filepath)
        root = remove_namespaces(tree).getroot()
    except ET.ParseError as e:
        logging.error(f"[{filename}] XML Syntax Error: The file is malformed or corrupted. Details: {e}")
        return None, None
    except PermissionError:
        logging.error(f"[{filename}] Permission Denied: Cannot read file. Ensure it is not locked by another process.")
        return None, None
    except Exception as e:
        logging.error(f"[{filename}] Unexpected error reading file. Details: {e}")
        return None, None

    utc_offset_str = root.get('utcOffset', '+05:30')
    offset_delta = get_utc_offset_delta(utc_offset_str)

    # Extract all CaRequestParameter values to accurately identify the channel name
    extracted_params = []
    for param in root.findall('.//CaRequestParameter'):
        val = param.find('parameterValue')
        if val is not None and val.text:
            extracted_params.append(val.text.strip())

    real_events = []
    skipped_events_count = 0
    
    event_nodes = root.findall('.//SiEvent')
    if not event_nodes:
        logging.warning(f"[{filename}] No <SiEvent> tags found in the provided file.")
        
    for si_event in event_nodes:
        time_node = si_event.find('displayDateTime')
        dur_node = si_event.find('displayDuration')
        
        if time_node is None or not time_node.text:
            skipped_events_count += 1
            continue
            
        if dur_node is None or not dur_node.text:
            skipped_events_count += 1
            continue
            
        try:
            local_time = datetime.strptime(time_node.text.strip(), "%Y/%m/%d %H:%M:%S")
            utc_start_time = local_time - offset_delta
            
            h, m, s = map(int, dur_node.text.strip().split(':'))
            duration = timedelta(hours=h, minutes=m, seconds=s)
        except ValueError as e:
            logging.error(f"[{filename}] Invalid Date/Time/Duration format found. Skipping specific event. Details: {e}")
            skipped_events_count += 1
            continue
        
        genre_id = CONFIG["FALLBACK_GENRE_ID"]
        parental_rating = CONFIG["FALLBACK_PARENTAL_RATING"]
        
        detail_node = si_event.find('SiEventDetail')
        if detail_node is not None:
            g_node = detail_node.find('genreId')
            p_node = detail_node.find('parentalRatingId')
            
            if g_node is not None and g_node.text and g_node.text.strip() != '0':
                genre_id = g_node.text.strip()
                
            if p_node is not None and p_node.text and p_node.text.strip() != '0':
                parental_rating = p_node.text.strip()
        
        translations = {}
        desc_nodes = si_event.findall('.//SiEventDescription')
            
        for desc in desc_nodes:
            lang_node = desc.find('displayLanguage')
            title_node = desc.find('eventName')
            summary_node = desc.find('eventDescription')
            
            if lang_node is not None and lang_node.text:
                lang = lang_node.text.strip().lower()
                title = title_node.text.strip() if (title_node is not None and title_node.text and title_node.text.strip()) else ""
                summary = summary_node.text.strip() if (summary_node is not None and summary_node.text and summary_node.text.strip()) else ""
                translations[lang] = {"title": title, "summary": summary}
                
        real_events.append({
            "start": utc_start_time,
            "duration": duration,
            "translations": translations,
            "genre_id": genre_id,
            "parental_rating": parental_rating
        })
        
    if skipped_events_count > 0:
        logging.warning(f"[{filename}] Parsed {len(real_events)} events; bypassed {skipped_events_count} invalid events.")
        
    return extracted_params, real_events

def build_eventis_xml(channel_name, events):
    """
    Constructs an eventIS/Stagis compliant XML string from the parsed events.
    """
    lines = []
    lines.append('<?xml version="1.0" encoding="utf-8"?>')
    lines.append('<DVB-EPG xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="1">')
    lines.append(f'  <Service id="{channel_name}">')
    
    event_counter = 0
    toggles = CONFIG["INCLUDE_DESCRIPTORS"]
    
    for day_offset in range(CONFIG["PLAYOUT_DURATION_DAYS"]):
        for event in events:
            current_start = event["start"] + timedelta(days=day_offset)
            current_stop = current_start + event["duration"]
            
            start_str = current_start.strftime("%Y-%m-%dT%H:%M:%SZ")
            stop_str = current_stop.strftime("%Y-%m-%dT%H:%M:%SZ")
            
            eng_title = event["translations"].get("eng", {}).get("title", "")
            hin_title = event["translations"].get("hin", {}).get("title", "")
            base_name = eng_title if eng_title else (hin_title if hin_title else "Unknown Event")
            base_name = html.escape(base_name)

            lines.append(f'    <Event id="{event_counter}" name="{base_name}" start="{start_str}" stop="{stop_str}" epgStart="{start_str}" epgStop="{stop_str}" serviceOffAir="false" scrambled="true">')
            
            # Optional: Short Event Descriptor
            if toggles.get("SHORT_EVENT", True):
                for lang in CONFIG["LANGUAGES"]:
                    title = event["translations"].get(lang, {}).get("title", "")
                    title = html.escape(title)
                    title_val = title if title else "\n        "
                    lines.append(f'      <ShortEventDescriptor languageCode="{lang}">')
                    lines.append(f'        <EventName>{title_val}</EventName>')
                    lines.append(f'      </ShortEventDescriptor>')
                    
            # Optional: Extended Event Descriptor
            if toggles.get("EXTENDED_EVENT", True):
                for lang in CONFIG["LANGUAGES"]:
                    summary = event["translations"].get(lang, {}).get("summary", "")
                    summary = html.escape(summary)
                    summary_val = summary if summary else "\n        "
                    lines.append(f'      <ExtendedEventDescriptor languageCode="{lang}">')
                    lines.append(f'        <Text>{summary_val}</Text>')
                    lines.append(f'      </ExtendedEventDescriptor>')

            # Optional: Parental Rating Descriptor
            if toggles.get("PARENTAL_RATING", True):
                lines.append(f'      <ParentalRatingDescriptor countryCode="{CONFIG["PARENTAL_COUNTRY_CODE"]}" rating="{event["parental_rating"]}"/>')
            
            # Optional: Content Descriptor
            if toggles.get("CONTENT", True):
                lines.append(f'      <ContentDescriptor nibbleLevel1="{event["genre_id"]}" nibbleLevel2="{CONFIG["CONTENT_NIBBLE_LEVEL_2"]}" userNibble1="{CONFIG["USER_NIBBLE_1"]}" userNibble2="{CONFIG["USER_NIBBLE_2"]}" />')
            
            lines.append('    </Event>')
            event_counter += 1
            
    lines.append('  </Service>')
    lines.append('</DVB-EPG>')
    
    return "\r\n".join(lines)

def main():
    logging.info("==================================================")
    logging.info("STARTING EPG BATCH CONVERSION PROCESS")
    logging.info("==================================================")
    
    # Initialize Configuration and Load Valid Channels
    allowed_channels = set()
    if CONFIG["USE_CHANNEL_FILTER"]:
        csv_path = CONFIG["CHANNEL_FILTER_CSV"]
        if os.path.exists(csv_path):
            try:
                # utf-8-sig safely decodes BOM characters applied by spreadsheet software
                with open(csv_path, "r", encoding="utf-8-sig") as f:
                    reader = csv.reader(f)
                    if CONFIG.get("CSV_HAS_HEADER", False):
                        next(reader, None)
                        
                    for row in reader:
                        if row and row[0].strip():
                            allowed_channels.add(row[0].strip().lower())
                            
                logging.info(f"Filter Enabled: Loaded {len(allowed_channels)} channels from '{csv_path}'.")
            except PermissionError:
                logging.error(f"FATAL: Permission denied to read '{csv_path}'. Process aborted.")
                return
            except Exception as e:
                logging.error(f"FATAL: Failed to read '{csv_path}'. Details: {e}")
                return
        else:
            logging.error(f"FATAL: Filter is enabled, but '{csv_path}' was not found in the directory.")
            return
    else:
        logging.info("Filter Disabled: Proceeding to process all target files.")

    # Validate Directories
    input_dir = CONFIG['INPUT_DIR']
    output_dir = CONFIG['OUTPUT_DIR']
    
    if not os.path.exists(input_dir):
        logging.warning(f"Input directory '{input_dir}' missing. Initializing directory.")
        try:
            os.makedirs(input_dir)
            logging.info(f"Please stage the source XML files within '{input_dir}' and execute the script again.")
        except Exception as e:
            logging.error(f"FATAL: Failed to initialize input directory. Details: {e}")
        return

    if not os.path.exists(output_dir):
        try:
            os.makedirs(output_dir)
        except Exception as e:
            logging.error(f"FATAL: Failed to initialize output directory '{output_dir}'. Details: {e}")
            return

    xml_files = glob.glob(os.path.join(input_dir, "*.xml"))
    
    if not xml_files:
        logging.error(f"No XML files detected in '{input_dir}'. Terminating process.")
        return
        
    logging.info(f"Detected {len(xml_files)} XML files. Initiating parsing sequence...")
    logging.info("-" * 50)
    
    # Process Metrics Trackers
    count_success = 0
    count_skipped_filter = 0
    count_skipped_invalid = 0
    count_failed = 0
    processed_channels = set() 
    
    for filepath in xml_files:
        filename = os.path.basename(filepath)
        
        extracted_params, real_events = parse_tata_play_file(filepath)
        
        if extracted_params is None:
            count_failed += 1
            continue
            
        if not real_events:
            logging.warning(f"[{filename}] SKIPPED: Insufficient valid event data extracted.")
            count_skipped_invalid += 1
            continue
            
        # Channel Validation Logic
        channel_name = "Unknown_Channel"
        
        if CONFIG["USE_CHANNEL_FILTER"]:
            match_found = False
            for param in extracted_params:
                if param.lower() in allowed_channels:
                    channel_name = param
                    match_found = True
                    break
                    
            if not match_found:
                logging.info(f"[{filename}] SKIPPED: Channel data does not map to the configured validation list.")
                count_skipped_filter += 1
                continue
        else:
            # Fallback evaluation if filtering is disabled
            for param in extracted_params:
                if not param.isdigit() and param.lower() not in ["fta complimentary", "introductory", "fta basic pack", "ssp_temp"]:
                    channel_name = param
                    break
            
        # Payload Generation
        try:
            xml_output = build_eventis_xml(channel_name, real_events)
            
            safe_channel_name = channel_name.replace(' ', '_').replace('/', '-').replace('\\', '-')
            output_filename = f"eventIS_{filename}" 
            output_filepath = os.path.join(output_dir, output_filename)
            
            with open(output_filepath, "w", encoding="utf-8", newline="") as f:
                f.write(xml_output)
                
            logging.info(f"[{filename}] SUCCESS -> Matched '{channel_name}', generated payload: {output_filename}.")
            count_success += 1
            processed_channels.add(channel_name)
            
        except PermissionError:
            logging.error(f"[{filename}] FAILED: Write permission denied for '{output_filename}'.")
            count_failed += 1
        except Exception as e:
            logging.error(f"[{filename}] FAILED: Unhandled exception during XML build. Details: {e}")
            count_failed += 1
        
    logging.info("-" * 50)
    logging.info(f"Compressing output artifacts into standard archive...")
    
    try:
        zip_filename = "Generated eventIS Files"
        shutil.make_archive(zip_filename, 'zip', output_dir)
        logging.info(f"Archive generated successfully: {zip_filename}.zip")
    except PermissionError:
        logging.error(f"FAILED: Archive creation denied. Verify folder permissions.")
    except Exception as e:
        logging.error(f"FAILED: Archiving process encountered an error. Details: {e}")
        
    # ==========================================
    # EXECUTION METRICS
    # ==========================================
    logging.info("==================================================")
    logging.info("PROCESS EXECUTION SUMMARY")
    logging.info("==================================================")
    logging.info(f"Total Files Scanned       : {len(xml_files)}")
    logging.info(f"Unique Channels Processed : {len(processed_channels)}")
    logging.info(f"Total Files Converted     : {count_success}")
    logging.info(f"Skipped (Unlisted)        : {count_skipped_filter}")
    logging.info(f"Skipped (Data Missing)    : {count_skipped_invalid}")
    logging.info(f"Process Failures          : {count_failed}")
    logging.info("==================================================")

if __name__ == "__main__":
    main()