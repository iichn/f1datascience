"""Build the local submission archive from the v2 documents and demo ZIP."""
import json
from zipfile import ZIP_DEFLATED, ZipFile

from package_distribution import ROOT

DELIVERABLES = ROOT/'deliverables'
REPORT = DELIVERABLES/'report/02_Отчёт_Formula_1_v2'
SLIDES = DELIVERABLES/'slides/03_Презентация_Formula_1_v2'


def main():
    metadata = json.loads((DELIVERABLES/'report/content.json').read_text(encoding='utf-8'))
    folder = DELIVERABLES/'submission'
    folder.mkdir(parents=True, exist_ok=True)
    output = folder/(metadata['title'] + '.zip')
    members = {
        '02_Отчёт_Formula_1.docx': REPORT.with_suffix('.docx'),
        '02_Отчёт_Formula_1.pdf': REPORT.with_suffix('.pdf'),
        '03_Презентация_Formula_1.pptx': SLIDES.with_suffix('.pptx'),
        '03_Презентация_Formula_1.pdf': SLIDES.with_suffix('.pdf'),
        '05_Distribution.zip': DELIVERABLES/'distribution/05_Distribution.zip',
    }
    for source in members.values():
        if not source.is_file():
            raise FileNotFoundError(source)
    authors = '\n'.join([f"Группа: {metadata['group']}", '', *metadata['authors'], ''])
    temporary = folder/'submission.zip.tmp'
    with ZipFile(temporary, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr('01_Авторы.txt', authors.encode('utf-8-sig'))
        for name, source in members.items():
            archive.write(source, name)
        archive.writestr('04_GitHub.txt', 'https://github.com/iichn/f1datascience\n')
    with ZipFile(temporary) as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise RuntimeError(f'Corrupt ZIP member: {bad_member}')
    temporary.replace(output)
    print(f'{output} ({output.stat().st_size:,} bytes)')


if __name__ == '__main__':
    main()
