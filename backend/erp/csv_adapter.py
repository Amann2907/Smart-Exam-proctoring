"""
CSV & Excel (.xlsx) ERP fallback importer using Python stdlib only.
Supports dry-run validation preview and idempotent upserts for
departments, courses, students, and exam assignments.
"""

import csv
import io
import zipfile
import xml.etree.ElementTree as ET


def parse_tabular_bytes(file_bytes: bytes, filename: str) -> list[dict]:
    """Parse .csv or .xlsx bytes into a list of stripped lowercase-keyed row dicts."""
    lower_name = (filename or '').lower()
    if lower_name.endswith('.xlsx'):
        return _parse_xlsx_bytes(file_bytes)
    return _parse_csv_bytes(file_bytes)


def _parse_csv_bytes(file_bytes: bytes) -> list[dict]:
    text = file_bytes.decode('utf-8-sig', errors='replace')
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for raw in reader:
        cleaned = {
            (k or '').strip().lower(): (v or '').strip()
            for k, v in raw.items() if k is not None
        }
        if any(cleaned.values()):
            rows.append(cleaned)
    return rows


def _parse_xlsx_bytes(file_bytes: bytes) -> list[dict]:
    """Minimal pure-stdlib OOXML (.xlsx) worksheet reader for the first sheet."""
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
        shared_strings = []
        if 'xl/sharedStrings.xml' in zf.namelist():
            root = ET.fromstring(zf.read('xl/sharedStrings.xml'))
            for si in root.iter():
                if si.tag.endswith('}si') or si.tag == 'si':
                    parts = [t.text or '' for t in si.iter() if t.tag.endswith('}t') or t.tag == 't']
                    shared_strings.append(''.join(parts))

        sheet_names = sorted(n for n in zf.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml'))
        if not sheet_names:
            return []

        sheet_root = ET.fromstring(zf.read(sheet_names[0]))
        grid = []
        for row_el in sheet_root.iter():
            if not (row_el.tag.endswith('}row') or row_el.tag == 'row'):
                continue
            row_vals = []
            for c_el in row_el:
                if not (c_el.tag.endswith('}c') or c_el.tag == 'c'):
                    continue
                cell_type = c_el.attrib.get('t', '')
                val = ''
                if cell_type == 'inlineStr':
                    val = ''.join(t.text or '' for t in c_el.iter() if t.tag.endswith('}t') or t.tag == 't')
                else:
                    v_el = next((ch for ch in c_el if ch.tag.endswith('}v') or ch.tag == 'v'), None)
                    if v_el is not None and v_el.text is not None:
                        if cell_type == 's' and v_el.text.isdigit():
                            idx = int(v_el.text)
                            val = shared_strings[idx] if idx < len(shared_strings) else ''
                        else:
                            val = v_el.text
                row_vals.append(val.strip())
            if any(row_vals):
                grid.append(row_vals)

        if len(grid) < 2:
            return []
        headers = [h.strip().lower() for h in grid[0]]
        result = []
        for row_vals in grid[1:]:
            row_dict = {}
            for idx, h in enumerate(headers):
                if h:
                    row_dict[h] = row_vals[idx] if idx < len(row_vals) else ''
            if any(row_dict.values()):
                result.append(row_dict)
        return result


CSV_TEMPLATES = {
    'students': 'roll_number,registration_no,name,email,department_code,semester,batch_year,status,external_erp_id\n',
    'departments': 'code,name,external_erp_id\n',
    'courses': 'code,name,department_code,semester,credits,external_erp_id\n',
    'assignments': 'roll_number,email,eligibility_status,custom_duration_minutes\n',
}
