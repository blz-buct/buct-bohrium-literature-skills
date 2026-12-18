"""Editable single-series comparisons sourced directly from an extracted paper table."""
import io
import re
import zipfile
from decimal import Decimal
from xml.etree import ElementTree as ET


def source_series(table, metric):
    rows = table.get("rows") or []
    if not 3 <= len(rows) <= 9:
        raise ValueError("Select a table with a header and two to eight observed categories.")
    header = [str(c or "").strip() for c in rows[0]]
    if not metric or header.count(metric) != 1 or header.index(metric) == 0:
        raise ValueError("Set measure to one exact numeric column header; the first column names the categories.")
    if any(re.search(r"\b(?:SD|SE|SEM|CI|IQR|confidence interval)\b|标准差|置信区间", name, re.I) for name in header):
        raise ValueError("Use the native table to retain the reported uncertainty columns.")
    col = header.index(metric)
    points = []
    seen = set()
    suffixes = set()
    for index, row in enumerate(rows[1:], 2):
        if len(row) != len(header):
            raise ValueError("The source table has unequal row lengths.")
        category = str(row[0] or "").strip()
        raw = "" if row[col] is None else str(row[col]).strip()
        match = re.fullmatch(r"([+\-−]?(?:\d+(?:\.\d+)?|\.\d+))\s*(%?)", raw)
        if not category or category in seen or not match:
            raise ValueError("Row %d needs a unique category and one reported numeric observation." % index)
        number = Decimal(match[1].replace("−", "-"))
        if len(number.as_tuple().digits) > 15 or (number and abs(number.adjusted()) > 300):
            raise ValueError("Row %d exceeds editable spreadsheet precision." % index)
        points.append({"row": index, "column": col + 1, "category": category, "source_text": raw, "value": float(number)})
        seen.add(category)
        suffixes.add(match[2])
    if len(suffixes) > 1:
        raise ValueError("Percent and unmarked cells are mixed; retain the native table.")
    unit = " (%)" if "%" in suffixes and "%" not in metric else ""
    return {"anchor": table["id"], "page": table.get("page"), "measure": metric, "series_name": metric + unit, "points": points}


def add_chart(slide, series, box):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
    from pptx.util import Pt
    data = CategoryChartData()
    data.categories = [p["category"] for p in series["points"]]
    values = [p["value"] for p in series["points"]]
    data.add_series(series["series_name"], values)
    shape = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, *box, data)
    shape.name = "Paper chart " + series["anchor"]
    chart = shape.chart
    chart.has_legend = False
    chart.has_title = True
    chart.chart_title.text_frame.text = series["series_name"]
    chart.chart_title.text_frame.paragraphs[0].font.size = Pt(13)
    chart.category_axis.reverse_order = True
    chart.category_axis.tick_labels.font.size = Pt(11)
    chart.value_axis.tick_labels.font.size = Pt(10)
    if min(values) >= 0:
        chart.value_axis.minimum_scale = 0
    elif max(values) <= 0:
        chart.value_axis.maximum_scale = 0
    plot = chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    plot.data_labels.font.size = Pt(11)


def workbook_cells(blob):
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            strings = ["".join(n.text or "" for n in li.findall(".//s:t", ns)) for li in root.findall("s:si", ns)]
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        result = {}
        for cell in sheet.findall(".//s:c", ns):
            value = cell.findtext("s:v", namespaces=ns)
            if cell.get("t") == "s":
                value = strings[int(value)]
            result[cell.get("r")] = value
    return result


def verify(slide_chart, expected):
    series = slide_chart.series
    categories = [c.label for c in slide_chart.plots[0].categories]
    points = expected["points"]
    if (len(series) != 1 or series[0].name != expected["series_name"]
            or categories != [p["category"] for p in points]
            or list(series[0].values) != [p["value"] for p in points]):
        return False
    cells = workbook_cells(slide_chart.part.chart_workbook.xlsx_part.blob)
    if cells.get("B1") != expected["series_name"]:
        return False
    for row, point in enumerate(points, 2):
        if cells.get("A%d" % row) != point["category"] or cells.get("B%d" % row) is None:
            return False
        if Decimal(cells["B%d" % row]) != Decimal(point["source_text"].rstrip("%").strip().replace("−", "-")):
            return False
    return True
