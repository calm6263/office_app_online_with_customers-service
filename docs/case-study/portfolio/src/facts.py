"""Measured numbers used in every text and picture: change them here only."""
TESTS = '214'
COVERAGE = '84%'
USERS = '150'
REQUESTS = {'ru': '15 224', 'en': '15,224', 'ar': '15224'}
MEDIAN, P95 = '68', '480'            # ms
TABLES = '22'                        # tables protected by row-level security


def strip_dates(path):
    """Office files keep creation dates in their metadata and zip entries: both are removed."""
    import re
    import shutil
    import zipfile
    with zipfile.ZipFile(path) as old, zipfile.ZipFile(path + '.new', 'w', zipfile.ZIP_DEFLATED) as new:
        for item in old.infolist():
            data = old.read(item)
            if item.filename == 'docProps/core.xml':
                data = re.sub(rb'<(dcterms:\w+)[^>]*>[^<]*</\1>|<cp:lastPrinted>[^<]*</cp:lastPrinted>|<cp:revision>[^<]*</cp:revision>', b'', data)
            new.writestr(zipfile.ZipInfo(item.filename), data, zipfile.ZIP_DEFLATED)   # ZipInfo without a date
    shutil.move(path + '.new', path)


def strip_pdf(path):
    """Blanks dates and tool names in the PDF metadata without moving any byte."""
    import re
    data = open(path, 'rb').read()
    blank = lambda m: b' ' * len(m[0])
    for key in (rb'CreationDate', rb'ModDate', rb'Producer', rb'Creator'):
        data = re.sub(rb'/' + key + rb'\s*(\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f]*>)', blank, data)
    data = re.sub(rb'<(xmp:\w*Date)>[^<]*</\1>', blank, data)
    open(path, 'wb').write(data)
