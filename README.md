# The Deduplicator App

A macOS-focused Python GUI application for detecting and managing duplicate images using perceptual hashing (pHash). The tool is designed for practical, real-world photo management scenarios where accuracy, performance, and usability are all required.

---

## Overview

**The Deduplicator App** scans a target folder, identifies visually similar images, and automatically moves duplicate files into a dedicated subfolder while keeping the most recent file in the original location. The application provides a graphical user interface, real-time progress tracking with ETA estimation, and native macOS notifications upon completion.

This project is suitable for photographers, designers, data analysts, and developers who need a reliable way to clean up large image collections.

---

## Key Features

* **Perceptual hash (pHash)–based image comparison** to detect visually similar images, not just identical files
* **Automatic duplicate handling**: keeps the latest modified file and moves older duplicates to a separate folder
* **Smooth progress reporting** with percentage and estimated remaining time (ETA)
* **Native macOS notifications** when analysis completes
* **CSV audit log** for traceability of detected duplicate groups
* **Single-window Tkinter GUI**, no command-line interaction required
* **Parallel processing** for improved performance on large image sets

---

## How It Works

1. Recursively scans the selected folder for supported image formats
2. Extracts image metadata (resolution, file size) and computes perceptual hashes
3. Groups images by metadata and compares hashes within each group
4. Identifies duplicates using configurable Hamming distance and filename similarity thresholds
5. Retains the most recently modified image in the original folder
6. Moves other duplicates to a `重複資料夾` subdirectory
7. Generates a CSV log recording duplicate groupings

---

## Supported Image Formats

* JPG / JPEG
* PNG
* WEBP
* TIFF / TIF

---

## Requirements

* macOS (tested on Apple Silicon and Intel)
* Python **3.9** or later
* Python packages:

  * Pillow
  * imagehash

---

## Installation

Clone the repository:

```bash
git clone https://github.com/lawrencekuo1118/the_deduplicator_app.git
cd the_deduplicator_app
```

Install dependencies:

```bash
pip install -r requirements.txt
```

(Optional, macOS) Make the script executable:

```bash
chmod +x image_dedupe_gui.py
```

---

## Usage

Run the application:

```bash
python3 image_dedupe_gui.py
```

Or, on macOS:

```bash
./image_dedupe_gui.py
```

Then:

1. Select the target image folder
2. Click **Start Analysis**
3. Review results and open the duplicate folder or CSV log if needed

---

## Output Artifacts

* **Duplicate Folder**: `重複資料夾/`

  * Contains all detected duplicate images (excluding the most recent file in each group)
* **CSV Log**: `duplicate_log_<timestamp>.csv`

  * Records duplicate group IDs and original file paths

These outputs are intentionally excluded from version control via `.gitignore`.

---

## Configuration

Key thresholds can be adjusted directly in the source code:

* `HAMMING_THRESHOLD`: Controls visual similarity sensitivity
* `NAME_SIMILARITY_THRESHOLD`: Additional filename similarity check
* `MAX_WORKERS`: Thread pool size for parallel processing

---

## Design Notes

* Emphasis on **deterministic behavior** and **auditability** rather than aggressive deletion
* File moves are preferred over deletions to reduce risk
* GUI responsiveness is maintained via background threading

---

## Limitations

* No undo mechanism after files are moved
* Not optimized for network drives or extremely slow I/O environments
* GUI only (no CLI mode in the current version)

---

## Roadmap (Planned Enhancements)

* Command-line (CLI) mode for batch automation
* Preview thumbnails for duplicate groups
* Undo / restore functionality
* Packaging as a standalone macOS `.app`
* Optional cross-platform support (Windows / Linux)

---

## License

This project is currently released without a formal open-source license. If you intend to use, modify, or redistribute it beyond personal use, please contact the author.

---

## Author

Lawrence Kuo
GitHub: [https://github.com/lawrencekuo1118](https://github.com/lawrencekuo1118)

---

## Disclaimer

This tool moves files on disk. Always back up important data before running the application on large or irreplaceable image collections.
