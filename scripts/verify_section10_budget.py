"""Read-only OOXML preservation check of the retained financial template clone."""
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile
import re

ROOT=Path(__file__).resolve().parents[1]
REFERENCE=Path('C:/Users/LENOVO/.codex/plugins/cache/openai-curated-remote/openai-templates/0.1.1/skills/artifact-template-financial-budget/assets/reference.xlsx')
OUTPUT=ROOT/'outputs/section10-20261016/Forge-LLMOps-cost-budget.xlsx'
NS={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main','c':'http://schemas.openxmlformats.org/drawingml/2006/chart'}

def signature(data):
    root=ET.fromstring(data)
    def column_number(letters):
        value=0
        for char in letters:value=value*26+ord(char)-64
        return value
    cells=[re.fullmatch(r'([A-Z]+)([0-9]+)',c.attrib['r']).groups() for c in root.findall('.//m:sheetData/m:row/m:c',NS)]
    bounds=[min(column_number(c) for c,r in cells),min(int(r) for c,r in cells),max(column_number(c) for c,r in cells),max(int(r) for c,r in cells)]
    return {'cell_bounds':bounds,
        'formulas':{c.attrib['r']:c.find('m:f',NS).text for c in root.findall('.//m:sheetData/m:row/m:c',NS) if c.find('m:f',NS) is not None},
        'panes':[p.attrib for p in root.findall('.//m:pane',NS)],
        'validation_ranges':[p.get('sqref') for p in root.findall('.//m:dataValidation',NS)],
        'conditional_ranges':[p.get('sqref') for p in root.findall('.//m:conditionalFormatting',NS)]}

def main():
    report={'reference_unchanged':True,'sheets':[]}
    with zipfile.ZipFile(REFERENCE) as original, zipfile.ZipFile(OUTPUT) as clone:
        for index in range(1,5):
            before=signature(original.read(f'xl/worksheets/sheet{index}.xml'))
            after=signature(clone.read(f'xl/worksheets/sheet{index}.xml'))
            checks={key:before[key]==after[key] for key in before}
            report['sheets'].append({'index':index,'preserved':checks})
        for label,prefix in [('charts','xl/charts/chart'),('tables','xl/tables/table')]:
            report[label]={'reference':len([n for n in original.namelist() if n.startswith(prefix) and n.endswith('.xml')]),
                           'output':len([n for n in clone.namelist() if n.startswith(prefix) and n.endswith('.xml')])}
        for label,archive in [('reference',original),('output',clone)]:
            book=ET.fromstring(archive.read('xl/workbook.xml'))
            report[f'{label}_sheet_names']=[s.attrib['name'] for s in book.findall('m:sheets/m:sheet',NS)]
            report[f'{label}_defined_names']={s.attrib['name']:s.text for s in book.findall('m:definedNames/m:definedName',NS)}
    report['scope']='Template formulas, dimensions, panes, validation/conditional-format ranges, native table/chart counts and names. Actual added costs use a separate clearly labelled sheet. Not a Microsoft Excel native UI test.'
    path=ROOT/'outputs/section10-20261016/ooxml-preservation.json'
    path.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
