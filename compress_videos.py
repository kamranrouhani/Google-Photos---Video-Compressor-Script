#!/usr/bin/env python3
"""
Google Photos Video Compression Script
Converts videos to 1080p H.265 while preserving metadata from JSON files
Size-based compression: <15MB = copy, 15MB-3GB = normal, >3GB = aggressive
Skips already processed files
"""

import os
import json
import subprocess
import sys
import shutil
import time
from pathlib import Path
from datetime import datetime, timedelta

# ==================== DEFAULT CONFIGURATION ====================
# These are default values - you'll be prompted to confirm or change them
DEFAULT_INPUT_DIR = "/path/to/your/videos"
DEFAULT_OUTPUT_DIR = "/path/to/compressed_videos"
DEFAULT_SMALL_FILE_THRESHOLD_MB = 15  # Files under this size will be copied without compression
DEFAULT_LARGE_FILE_THRESHOLD_GB = 3   # Files over this size get aggressive compression
DEFAULT_SKIP_EXISTING = True           # Skip files that already exist in output
# ===============================================================

def get_user_input():
    """Get configuration from user with defaults"""
    print("=" * 70)
    print("VIDEO COMPRESSION CONFIGURATION")
    print("=" * 70)
    print("\nPress Enter to use default values shown in [brackets]\n")
    
    # Input directory
    input_dir = input(f"Input directory [{DEFAULT_INPUT_DIR}]: ").strip()
    if not input_dir:
        input_dir = DEFAULT_INPUT_DIR
    
    if not os.path.exists(input_dir):
        print(f"ERROR: Input directory does not exist: {input_dir}")
        sys.exit(1)
    
    # Output directory
    output_dir = input(f"Output directory [{DEFAULT_OUTPUT_DIR}]: ").strip()
    if not output_dir:
        output_dir = DEFAULT_OUTPUT_DIR
    
    # Small file threshold
    small_threshold_input = input(f"Small file threshold in MB (files under this will be copied) [{DEFAULT_SMALL_FILE_THRESHOLD_MB}]: ").strip()
    if not small_threshold_input:
        small_threshold_mb = DEFAULT_SMALL_FILE_THRESHOLD_MB
    else:
        try:
            small_threshold_mb = int(small_threshold_input)
        except ValueError:
            print(f"Invalid input, using default: {DEFAULT_SMALL_FILE_THRESHOLD_MB} MB")
            small_threshold_mb = DEFAULT_SMALL_FILE_THRESHOLD_MB
    
    # Large file threshold
    large_threshold_input = input(f"Large file threshold in GB (files over this get aggressive compression) [{DEFAULT_LARGE_FILE_THRESHOLD_GB}]: ").strip()
    if not large_threshold_input:
        large_threshold_gb = DEFAULT_LARGE_FILE_THRESHOLD_GB
    else:
        try:
            large_threshold_gb = int(large_threshold_input)
        except ValueError:
            print(f"Invalid input, using default: {DEFAULT_LARGE_FILE_THRESHOLD_GB} GB")
            large_threshold_gb = DEFAULT_LARGE_FILE_THRESHOLD_GB
    
    # Skip existing files
    skip_existing_input = input(f"Skip files that already exist in output? (y/n) [{'y' if DEFAULT_SKIP_EXISTING else 'n'}]: ").strip().lower()
    if not skip_existing_input:
        skip_existing = DEFAULT_SKIP_EXISTING
    else:
        skip_existing = skip_existing_input in ['y', 'yes']
    
    # Convert to bytes
    small_threshold_bytes = small_threshold_mb * 1024 * 1024
    large_threshold_bytes = large_threshold_gb * 1024 * 1024 * 1024
    
    # Confirmation
    print("\n" + "=" * 70)
    print("CONFIGURATION SUMMARY")
    print("=" * 70)
    print(f"Input directory:       {input_dir}")
    print(f"Output directory:      {output_dir}")
    print(f"Small file threshold:  {small_threshold_mb} MB")
    print(f"Large file threshold:  {large_threshold_gb} GB")
    print(f"Skip existing files:   {skip_existing}")
    print("=" * 70)
    
    confirm = input("\nProceed with these settings? (y/n): ").strip().lower()
    if confirm not in ['y', 'yes']:
        print("Aborted.")
        sys.exit(0)
    
    return {
        'input_dir': input_dir,
        'output_dir': output_dir,
        'small_threshold': small_threshold_bytes,
        'large_threshold': large_threshold_bytes,
        'skip_existing': skip_existing
    }

def check_dependencies():
    """Check if required tools are installed"""
    # Check ffmpeg
    try:
        subprocess.run(['ffmpeg', '-version'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("ERROR: ffmpeg not found")
        print("Install with: sudo apt install ffmpeg -y")
        sys.exit(1)
    
    # Check exiftool - try multiple possible paths
    exiftool_paths = ['exiftool', '/usr/bin/exiftool', '/usr/local/bin/exiftool']
    exiftool_found = False
    
    for path in exiftool_paths:
        try:
            subprocess.run([path, '-ver'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            exiftool_found = True
            break
        except (subprocess.CalledProcessError, FileNotFoundError):
            continue
    
    if not exiftool_found:
        print("ERROR: exiftool not found")
        print("Install with: sudo apt install libimage-exiftool-perl -y")
        sys.exit(1)

def get_video_files(directory):
    """Get all video files in directory"""
    video_extensions = {'.mp4', '.mov', '.3gp', '.MOV'}
    video_files = []
    
    for file in Path(directory).iterdir():
        if file.suffix in video_extensions and not file.name.startswith('.'):
            video_files.append(file)
    
    return sorted(video_files)

def read_metadata_json(video_path):
    """Read metadata from corresponding JSON file"""
    # Try different JSON naming patterns from Google Takeout
    json_patterns = [
        video_path.with_suffix(video_path.suffix + '.supplemental-metadata.json'),
        video_path.with_suffix(video_path.suffix + '.supplemental-metadat.json'),
        video_path.with_suffix(video_path.suffix + '.supplemental-m.json'),
        video_path.with_suffix(video_path.suffix + '.supplement.json'),
        video_path.with_suffix(video_path.suffix + '.supplemen.json'),
        video_path.with_suffix(video_path.suffix + '.supp.json'),
        video_path.with_suffix(video_path.suffix + '.supplemental-metad.json'),
    ]
    
    for json_path in json_patterns:
        if json_path.exists():
            try:
                with open(json_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except json.JSONDecodeError:
                print(f"Warning: Could not parse JSON for {video_path.name}")
                return None
    
    # No JSON file found - return None, will use native metadata
    return None

def convert_video(input_path, output_path, metadata, compression_level="normal"):
    """Convert video to 1080p H.265 with metadata preservation
    
    compression_level: 'normal' or 'aggressive'
    """
    
    # Compression settings based on level
    if compression_level == "aggressive":
        crf = '32'  # Higher CRF = more compression, lower quality (but still good)
        preset = 'fast'  # Faster encoding, slightly less efficient compression
        scale = 'scale=-2:720'  # Downscale to 720p for very large files
        audio_bitrate = '96k'  # Lower audio bitrate
    else:  # normal
        crf = '28'
        preset = 'medium'
        scale = 'scale=-2:1080'  # 1080p
        audio_bitrate = '128k'
    
    # FFmpeg conversion command
    # -map_metadata 0: Copy all metadata from input to output
    cmd = [
        'ffmpeg',
        '-i', str(input_path),
        '-c:v', 'libx265',
        '-crf', crf,
        '-preset', preset,
        '-vf', scale,
        '-c:a', 'aac',
        '-b:a', audio_bitrate,
        '-map_metadata', '0',  # Copy metadata from source
        '-movflags', '+faststart',
        '-y',  # Overwrite output file if exists
        str(output_path)
    ]
    
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        return True
    except subprocess.CalledProcessError as e:
        print(f"ERROR converting {input_path.name}: {e.stderr.decode()[:200]}")
        return False

def copy_file_with_metadata(input_path, output_path, metadata):
    """Copy file without compression and preserve metadata"""
    try:
        shutil.copy2(input_path, output_path)
        # Only write Google Takeout metadata if it exists
        if metadata:
            write_metadata(output_path, metadata)
        return True
    except Exception as e:
        print(f"ERROR copying {input_path.name}: {e}")
        return False

def write_metadata(video_path, metadata):
    """Write metadata to video file using exiftool
    This is only for Google Takeout JSON metadata
    """
    if not metadata:
        return
    
    exif_commands = [
        '/usr/bin/exiftool',
        '-overwrite_original',
    ]
    
    # Set creation date from photoTakenTime
    if 'photoTakenTime' in metadata and 'timestamp' in metadata['photoTakenTime']:
        timestamp = int(metadata['photoTakenTime']['timestamp'])
        date_str = datetime.fromtimestamp(timestamp).strftime('%Y:%m:%d %H:%M:%S')
        
        exif_commands.extend([
            f'-CreateDate={date_str}',
            f'-DateTimeOriginal={date_str}',
            f'-ModifyDate={date_str}',
            f'-MediaCreateDate={date_str}',
            f'-MediaModifyDate={date_str}',
            f'-TrackCreateDate={date_str}',
            f'-TrackModifyDate={date_str}',
        ])
    
    # Set GPS coordinates from geoData
    if 'geoData' in metadata:
        geo = metadata['geoData']
        if geo.get('latitude') and geo.get('longitude'):
            lat = geo['latitude']
            lon = geo['longitude']
            
            exif_commands.extend([
                f'-GPSLatitude={abs(lat)}',
                f'-GPSLatitudeRef={"N" if lat >= 0 else "S"}',
                f'-GPSLongitude={abs(lon)}',
                f'-GPSLongitudeRef={"E" if lon >= 0 else "W"}',
            ])
            
            if 'altitude' in geo and geo['altitude']:
                exif_commands.append(f'-GPSAltitude={geo["altitude"]}')
    
    exif_commands.append(str(video_path))
    
    try:
        subprocess.run(exif_commands, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    except subprocess.CalledProcessError as e:
        print(f"Warning: Could not write metadata for {video_path.name}")

def format_size(bytes):
    """Format bytes to human readable size"""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes < 1024.0:
            return f"{bytes:.2f} {unit}"
        bytes /= 1024.0
    return f"{bytes:.2f} TB"

def format_duration(seconds):
    """Format seconds to human readable duration"""
    return str(timedelta(seconds=int(seconds)))

def write_log_header(log_file):
    """Write CSV header to log file"""
    with open(log_file, 'w', encoding='utf-8') as f:
        f.write("Filename,Action,Input Size (bytes),Output Size (bytes),Input Size,Output Size,Reduction %,Duration (sec),Status,Error Message\n")

def write_log_entry(log_file, entry):
    """Write a log entry to the CSV file"""
    with open(log_file, 'a', encoding='utf-8') as f:
        # Escape commas in filename and error message
        filename = entry['filename'].replace(',', ';')
        error_msg = entry.get('error', '').replace(',', ';').replace('\n', ' ')
        
        f.write(f"{filename},{entry['action']},{entry['input_size_bytes']},{entry['output_size_bytes']},"
                f"{entry['input_size_human']},{entry['output_size_human']},{entry['reduction_pct']:.2f},"
                f"{entry['duration']:.2f},{entry['status']},{error_msg}\n")

def create_summary_table(log_file, stats):
    """Append a summary table to the log file"""
    with open(log_file, 'a', encoding='utf-8') as f:
        f.write("\n" + "="*100 + "\n")
        f.write("SUMMARY\n")
        f.write("="*100 + "\n\n")
        
        f.write(f"Total Files Found: {stats['total_files']}\n")
        f.write(f"Skipped (already processed): {stats['skipped']}\n")
        f.write(f"Processed: {stats['total_files'] - stats['skipped']}\n")
        f.write(f"Successful: {stats['successful']}\n")
        f.write(f"  - Copied (< threshold): {stats['copied']}\n")
        f.write(f"  - Normal Compression: {stats['normal_compressed']}\n")
        f.write(f"  - Aggressive Compression: {stats['aggressive_compressed']}\n")
        f.write(f"Failed: {stats['failed']}\n\n")
        
        f.write(f"Total Input Size: {format_size(stats['total_input_size'])} ({stats['total_input_size']:,} bytes)\n")
        f.write(f"Total Output Size: {format_size(stats['total_output_size'])} ({stats['total_output_size']:,} bytes)\n")
        f.write(f"Total Space Saved: {format_size(stats['total_input_size'] - stats['total_output_size'])}\n")
        
        if stats['total_input_size'] > 0:
            overall_reduction = ((stats['total_input_size'] - stats['total_output_size']) / stats['total_input_size']) * 100
            f.write(f"Overall Reduction: {overall_reduction:.2f}%\n")
        
        f.write(f"\nTotal Processing Time: {format_duration(stats['total_duration'])}\n")
        if stats['total_files'] - stats['skipped'] > 0:
            f.write(f"Average Time per File: {stats['total_duration']/(stats['total_files'] - stats['skipped']):.2f} seconds\n")

def main():
    print("=" * 70)
    print("GOOGLE PHOTOS VIDEO COMPRESSION SCRIPT")
    print("=" * 70)
    print()
    
    # Check dependencies first
    check_dependencies()
    
    # Get configuration from user
    config = get_user_input()
    
    INPUT_DIR = config['input_dir']
    OUTPUT_DIR = config['output_dir']
    SMALL_FILE_THRESHOLD = config['small_threshold']
    LARGE_FILE_THRESHOLD = config['large_threshold']
    SKIP_EXISTING = config['skip_existing']
    
    # Create log file with timestamp
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    LOG_FILE = os.path.join(OUTPUT_DIR, f'compression_log_{timestamp}.csv')
    
    print()
    print("=" * 70)
    print("STARTING COMPRESSION")
    print("=" * 70)
    print(f"\nLog file: {LOG_FILE}")
    print(f"\nCompression rules:")
    print(f"  < {format_size(SMALL_FILE_THRESHOLD)}: Copy without compression")
    print(f"  {format_size(SMALL_FILE_THRESHOLD)} - {format_size(LARGE_FILE_THRESHOLD)}: Normal compression (1080p, H.265, CRF 28)")
    print(f"  > {format_size(LARGE_FILE_THRESHOLD)}: Aggressive compression (720p, H.265, CRF 32)")
    print("=" * 70)
    
    # Create output directory
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Initialize log file
    write_log_header(LOG_FILE)
    
    # Get video files
    video_files = get_video_files(INPUT_DIR)
    
    if not video_files:
        print(f"\nNo video files found in {INPUT_DIR}")
        sys.exit(1)
    
    print(f"\nFound {len(video_files)} video files")
    print("\nStarting processing...\n")
    
    # Statistics tracking
    stats = {
        'total_files': len(video_files),
        'successful': 0,
        'failed': 0,
        'skipped': 0,
        'copied': 0,
        'normal_compressed': 0,
        'aggressive_compressed': 0,
        'total_input_size': 0,
        'total_output_size': 0,
        'total_duration': 0
    }
    
    script_start_time = time.time()
    
    for i, video_file in enumerate(video_files, 1):
        file_start_time = time.time()
        
        print(f"[{i}/{len(video_files)}] Processing: {video_file.name}")
        
        # Check if output file already exists
        output_file = Path(OUTPUT_DIR) / video_file.name
        
        if SKIP_EXISTING and output_file.exists():
            print(f"  → Already exists, skipping...")
            stats['skipped'] += 1
            
            # Log the skip
            log_entry = {
                'filename': video_file.name,
                'action': 'SKIPPED',
                'input_size_bytes': 0,
                'input_size_human': 'N/A',
                'output_size_bytes': 0,
                'output_size_human': 'N/A',
                'reduction_pct': 0.0,
                'duration': 0.0,
                'status': 'SKIPPED',
                'error': 'File already exists in output directory'
            }
            write_log_entry(LOG_FILE, log_entry)
            print()
            continue
        
        # Get file size
        input_size = video_file.stat().st_size
        stats['total_input_size'] += input_size
        
        # Read metadata (returns None if no JSON file - will use native metadata)
        metadata = read_metadata_json(video_file)
        
        if metadata:
            print(f"  → Found Google Takeout JSON metadata")
        else:
            print(f"  → No JSON metadata, will preserve native video metadata")
        
        # Log entry template
        log_entry = {
            'filename': video_file.name,
            'input_size_bytes': input_size,
            'input_size_human': format_size(input_size),
            'output_size_bytes': 0,
            'output_size_human': 'N/A',
            'reduction_pct': 0.0,
            'duration': 0.0,
            'status': 'FAILED',
            'error': ''
        }
        
        success = False
        
        # Decide action based on file size
        if input_size < SMALL_FILE_THRESHOLD:
            # Small file - just copy
            print(f"  → Small file ({format_size(input_size)}), copying without compression...")
            log_entry['action'] = 'COPY'
            
            if copy_file_with_metadata(video_file, output_file, metadata):
                output_size = output_file.stat().st_size
                stats['total_output_size'] += output_size
                stats['successful'] += 1
                stats['copied'] += 1
                success = True
                
                log_entry['output_size_bytes'] = output_size
                log_entry['output_size_human'] = format_size(output_size)
                log_entry['reduction_pct'] = 0.0
                log_entry['status'] = 'SUCCESS'
                
                print(f"  ✓ Copied: {format_size(output_size)}")
            else:
                stats['failed'] += 1
                log_entry['error'] = 'Copy failed'
                print(f"  ✗ FAILED")
                
        elif input_size > LARGE_FILE_THRESHOLD:
            # Large file - aggressive compression
            print(f"  → Large file ({format_size(input_size)}), using aggressive compression (720p)...")
            log_entry['action'] = 'COMPRESS_AGGRESSIVE'
            
            if convert_video(video_file, output_file, metadata, compression_level="aggressive"):
                # Only write Google Takeout metadata if it exists
                if metadata:
                    write_metadata(output_file, metadata)
                output_size = output_file.stat().st_size
                stats['total_output_size'] += output_size
                reduction = ((input_size - output_size) / input_size) * 100
                stats['successful'] += 1
                stats['aggressive_compressed'] += 1
                success = True
                
                log_entry['output_size_bytes'] = output_size
                log_entry['output_size_human'] = format_size(output_size)
                log_entry['reduction_pct'] = reduction
                log_entry['status'] = 'SUCCESS'
                
                print(f"  ✓ {format_size(input_size)} → {format_size(output_size)} ({reduction:.1f}% reduction)")
            else:
                stats['failed'] += 1
                log_entry['error'] = 'Compression failed'
                print(f"  ✗ FAILED")
                
        else:
            # Normal file - normal compression
            print(f"  → Normal file ({format_size(input_size)}), using standard compression (1080p)...")
            log_entry['action'] = 'COMPRESS_NORMAL'
            
            if convert_video(video_file, output_file, metadata, compression_level="normal"):
                # Only write Google Takeout metadata if it exists
                if metadata:
                    write_metadata(output_file, metadata)
                output_size = output_file.stat().st_size
                stats['total_output_size'] += output_size
                reduction = ((input_size - output_size) / input_size) * 100
                stats['successful'] += 1
                stats['normal_compressed'] += 1
                success = True
                
                log_entry['output_size_bytes'] = output_size
                log_entry['output_size_human'] = format_size(output_size)
                log_entry['reduction_pct'] = reduction
                log_entry['status'] = 'SUCCESS'
                
                print(f"  ✓ {format_size(input_size)} → {format_size(output_size)} ({reduction:.1f}% reduction)")
            else:
                stats['failed'] += 1
                log_entry['error'] = 'Compression failed'
                print(f"  ✗ FAILED")
        
        # Calculate duration
        file_duration = time.time() - file_start_time
        log_entry['duration'] = file_duration
        stats['total_duration'] += file_duration
        
        print(f"  Time: {file_duration:.2f}s")
        
        # Write to log
        write_log_entry(LOG_FILE, log_entry)
        
        print()
    
    # Calculate total script duration
    script_duration = time.time() - script_start_time
    stats['total_duration'] = script_duration
    
    # Summary
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Total files found:         {stats['total_files']}")
    print(f"Skipped (already exist):   {stats['skipped']}")
    print(f"Processed:                 {stats['total_files'] - stats['skipped']}")
    print(f"Successful:                {stats['successful']}")
    print(f"  - Copied:                {stats['copied']}")
    print(f"  - Normal compress:       {stats['normal_compressed']}")
    print(f"  - Aggressive compress:   {stats['aggressive_compressed']}")
    print(f"Failed:                    {stats['failed']}")
    print(f"\nTotal input size:  {format_size(stats['total_input_size'])}")
    print(f"Total output size: {format_size(stats['total_output_size'])}")
    
    if stats['total_input_size'] > 0:
        total_reduction = ((stats['total_input_size'] - stats['total_output_size']) / stats['total_input_size']) * 100
        print(f"Total reduction:   {total_reduction:.1f}%")
        print(f"Space saved:       {format_size(stats['total_input_size'] - stats['total_output_size'])}")
    
    print(f"\nTotal processing time: {format_duration(script_duration)}")
    if stats['total_files'] - stats['skipped'] > 0:
        print(f"Average time per file: {script_duration/(stats['total_files'] - stats['skipped']):.2f}s")
    print(f"\nLog file saved to: {LOG_FILE}")
    print("=" * 70)
    
    # Write summary to log file
    create_summary_table(LOG_FILE, stats)

if __name__ == "__main__":
    main()