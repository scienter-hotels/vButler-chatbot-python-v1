"""
Create new 13-topic KB file structure in blob_content/.
Reads YES/N/A entries from vButler_KB_Structure_Confirmation.xlsx.
Only creates files marked YES. Skips files that already exist.

Usage:
    python create_kb_structure.py
    python create_kb_structure.py --excel "C:/path/to/file.xlsx"
"""
import argparse
from pathlib import Path

try:
    import openpyxl
except ImportError:
    raise SystemExit("openpyxl is required: pip install openpyxl")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE = Path(__file__).parent / "blob_content"
DATE = "2026-11-25"

DEFAULT_EXCEL = Path(r"C:\Users\kavyas\Desktop\current\vButler_KB_Structure_Confirmation.xlsx")

# Row/column positions in the Excel sheet (1-based)
HEADER_ROW = 7      # Row with column headers ("Property", "general.md", ...)
DATA_START_ROW = 9  # First hotel data row
NOTES_COL = 15      # "Notes / Comments" column index

# Map from Excel column header → topic slug
TOPIC_COL_MAP = {
    "general.md":              "general",
    "rooms.md":                "rooms",
    "restaurants.md":          "restaurants",
    "pool.md":                 "pool",
    "spa.md":                  "spa",
    "gym-fitness.md":          "gym-fitness",
    "inhouse-activities.md":   "inhouse-activities",
    "outdoor-activities.md":   "outdoor-activities",
    "facilities-services.md":  "facilities-services",
    "policies.md":             "policies",
    "wellness-programmes.md":  "wellness-programmes",
    "events.md":               "events",
    "sustainability.md":       "sustainability",
}

# Map from hotel display name → blob folder name
FOLDER_MAP = {
    "Browns Hotels & Resorts (Group Level)":    "browns-hotels",
    "The Eden Beruwala":                         "eden-beruwala",
    "The Paradise Dambulla":                     "paradise-dambulla",
    "Hotel Sigiriya":                            "hotel-sigiriya",
    "Thaala Bentota":                            "thaala-bentota",
    "Club Hotel Dolphin (Negombo)":              "club-hotel-dolphin",
    "Dickwella Resort & Spa":                    "dickwella",
    "The Calm Resort & Spa, Pasikuda":           "calm-pasikuda",
    "Ayugiri Ayurveda Wellness Resort":          "ayugiri",
    "Newburgh Ella":                             "newburgh-ella",
    "Ayr Castle 1922":                           "ayr-castle",
    "Lantern Boutique Hotel":                    "lantern-boutique-hotel",
    "The Lavender House":                        "lavender-house",
}

TOPIC_TITLES = {
    "general":              "General Information & Overview",
    "rooms":                "Rooms & Accommodation",
    "restaurants":          "Dining & Restaurants",
    "pool":                 "Swimming Pool & Water Facilities",
    "spa":                  "Spa & Wellness Treatments",
    "gym-fitness":          "Gym & Fitness",
    "inhouse-activities":   "In-House Activities & Entertainment",
    "outdoor-activities":   "Outdoor Activities & Excursions",
    "facilities-services":  "Facilities & Guest Services",
    "policies":             "Hotel Policies",
    "wellness-programmes":  "Wellness Programmes & Retreats",
    "events":               "Meetings & Events",
    "sustainability":       "Sustainability & Environment",
}

TOPIC_DESCRIPTIONS = {
    "general":             ("hotel overview, location, address, contact details, check-in/out times, distances",
                            "rooms (see rooms.md), dining (see restaurants.md), facilities (see facilities-services.md)"),
    "rooms":               ("room types, sizes, occupancy, room amenities, bed types",
                            "room availability or pricing — use dynamic booking tools for live rates"),
    "restaurants":         ("dining venues, menus, opening hours, cuisine types, breakfast timings",
                            "room service policies (see policies.md), pricing (use dynamic tools)"),
    "pool":                ("swimming pool type, size, hours, pool bar, water facilities, pool rules",
                            "spa treatments (see spa.md), watersports excursions (see outdoor-activities.md)"),
    "spa":                 ("spa treatments, Ayuwasa services, treatment menu, spa hours, booking process",
                            "multi-day wellness packages (see wellness-programmes.md), gym (see gym-fitness.md)"),
    "gym-fitness":         ("gym equipment, fitness classes, opening hours, personal training",
                            "spa treatments (see spa.md), outdoor activities (see outdoor-activities.md)"),
    "inhouse-activities":  ("on-property activities, kids club, entertainment, game room, classes",
                            "outdoor excursions (see outdoor-activities.md), spa (see spa.md)"),
    "outdoor-activities":  ("excursions, day trips, nearby attractions arranged by hotel, outdoor adventures",
                            "in-property activities (see inhouse-activities.md)"),
    "facilities-services": ("WiFi, parking, airport transfers, concierge, currency exchange, laundry",
                            "dining (see restaurants.md), pool (see pool.md), spa (see spa.md)"),
    "policies":            ("check-in/out policy, cancellation policy, payment methods, dress code, pet policy",
                            "room availability or pricing — use dynamic booking tools"),
    "wellness-programmes": ("multi-day wellness packages, Ayurveda retreats, programme names, durations, inclusions",
                            "individual spa treatments (see spa.md)"),
    "events":              ("meeting rooms, event spaces, capacities, AV equipment, catering, wedding packages",
                            "hotel facilities (see facilities-services.md)"),
    "sustainability":      ("eco initiatives, certifications, BIGG CARE programme, environmental practices",
                            "general hotel info (see general.md)"),
}


# ---------------------------------------------------------------------------
# Excel reader
# ---------------------------------------------------------------------------

def read_excel(excel_path: Path) -> list[tuple[str, str, list[str]]]:
    """
    Returns list of (hotel_name, folder, [yes_topics]) tuples.
    Reads only rows/columns that are marked YES (case-insensitive).
    """
    wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
    ws = wb.active

    # Build column index → topic slug from the header row
    col_to_topic: dict[int, str] = {}
    for cell in ws[HEADER_ROW]:
        header = str(cell.value or "").strip()
        if header in TOPIC_COL_MAP:
            col_to_topic[cell.column] = TOPIC_COL_MAP[header]

    hotels: list[tuple[str, str, list[str]]] = []

    for row in ws.iter_rows(min_row=DATA_START_ROW, values_only=False):
        hotel_name = str(row[0].value or "").strip()
        if not hotel_name or hotel_name.startswith("Data sourced"):
            continue

        folder = FOLDER_MAP.get(hotel_name)
        if folder is None:
            print(f"  WARNING: unknown hotel name in Excel: {hotel_name!r} — skipped")
            continue

        yes_topics: list[str] = []
        for cell in row[1:]:
            if not hasattr(cell, "column"):
                continue
            topic = col_to_topic.get(cell.column)
            if topic and str(cell.value or "").strip().upper() == "YES":
                yes_topics.append(topic)

        hotels.append((hotel_name, folder, yes_topics))

    wb.close()
    return hotels


# ---------------------------------------------------------------------------
# File creator
# ---------------------------------------------------------------------------

def make_file(hotel_name: str, folder: str, topic: str) -> None:
    path = BASE / folder / f"{topic}.md"
    if path.exists():
        print(f"  SKIP (exists): {folder}/{topic}.md")
        return

    title = TOPIC_TITLES[topic]
    use_for, not_for = TOPIC_DESCRIPTIONS[topic]

    content = f"""# {hotel_name} — {title}

**Property:** {hotel_name}
**Category:** {topic}
**Last Updated:** {DATE}
**Provided by:** Hotel team

## Description
This file contains {topic.replace("-", " ")} information for {hotel_name}.
Use this file to answer guest questions about: {use_for}.
Do not use this file for: {not_for}.

---

[Content to be provided by hotel team]
"""
    path.write_text(content, encoding="utf-8")
    print(f"  CREATED: {folder}/{topic}.md")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Create KB file structure from Excel confirmation sheet.")
    parser.add_argument("--excel", default=str(DEFAULT_EXCEL), help="Path to the Excel confirmation file")
    parser.add_argument("--dry-run", action="store_true", help="Print what would be created without writing files")
    args = parser.parse_args()

    excel_path = Path(args.excel)
    if not excel_path.exists():
        raise SystemExit(f"Excel file not found: {excel_path}")

    print(f"Reading Excel: {excel_path}")
    hotels = read_excel(excel_path)
    print(f"Found {len(hotels)} hotels in Excel.\n")

    total = 0
    for hotel_name, folder, topics in hotels:
        print(f"{hotel_name} ({folder}) — {len(topics)} YES topics: {', '.join(topics)}")
        if not args.dry_run:
            (BASE / folder).mkdir(parents=True, exist_ok=True)
            for topic in topics:
                make_file(hotel_name, folder, topic)
        total += len(topics)

    action = "Would process" if args.dry_run else "Processed"
    print(f"\n{action} {total} files across {len(hotels)} hotels.")
    if args.dry_run:
        print("(dry-run — no files written)")


if __name__ == "__main__":
    main()
