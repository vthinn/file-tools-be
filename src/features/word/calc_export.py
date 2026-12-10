"""Apply print choices through LibreOffice Calc's local UNO connection."""

import json
import os
import subprocess
import sys
import time
import uuid

import uno
from com.sun.star.beans import PropertyValue


def prop(name, value):
    return PropertyValue(Name=name, Value=value)


def connect(name, process):
    context = uno.getComponentContext()
    resolver = context.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", context)
    for _ in range(100):
        try:
            remote = resolver.resolve(f"uno:pipe,name={name};urp;StarOffice.ComponentContext")
            return remote.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", remote)
        except Exception:
            if process.poll() is not None:
                break
            time.sleep(0.1)
    raise RuntimeError("Cannot connect to Calc")


def export(source, target, profile_url, options):
    pipe = uuid.uuid4().hex
    process = subprocess.Popen([
        os.environ.get("LIBREOFFICE_BIN", "soffice"), f"-env:UserInstallation={profile_url}",
        "--headless", "--norestore", "--nodefault", f"--accept=pipe,name={pipe};urp;StarOffice.ServiceManager",
    ])
    document = None
    try:
        desktop = connect(pipe, process)
        document = desktop.loadComponentFromURL(uno.systemPathToFileUrl(source), "_blank", 0, (
            prop("Hidden", True),
            prop("ReadOnly", True),
            prop("UpdateDocMode", uno.getConstantByName("com.sun.star.document.UpdateDocMode.NO_UPDATE")),
            prop("MacroExecutionMode", uno.getConstantByName("com.sun.star.document.MacroExecMode.NEVER_EXECUTE")),
        ))
        if document is None:
            raise RuntimeError("Cannot open workbook")

        sheets = list(document.getSheets())
        visible = {i + 1 for i, sheet in enumerate(sheets) if sheet.IsVisible}
        selected = set(options["sheets"]) or visible
        if not selected or not selected <= visible:
            raise ValueError("Invalid visible sheet selection")

        for index, sheet in enumerate(sheets, 1):
            if index not in selected:
                # Calc can print a hidden sheet when it has an explicit print area.
                if sheet.getPrintAreas():
                    sheet.setPrintAreas(())
                if sheet.IsVisible:
                    sheet.IsVisible = False
            elif options["sheets"] and not sheet.getPrintAreas():
                cursor = sheet.createCursor()
                cursor.gotoStartOfUsedArea(False)
                cursor.gotoEndOfUsedArea(True)
                sheet.setPrintAreas((cursor.getRangeAddress(),))

        if options["fitWidth"]:
            styles = document.getStyleFamilies().getByName("PageStyles")
            for style_name in {sheets[index - 1].PageStyle for index in selected}:
                style = styles.getByName(style_name)
                style.ScaleToPagesX = 1
                style.ScaleToPagesY = 0

        document.storeToURL(uno.systemPathToFileUrl(target), (
            prop("FilterName", "calc_pdf_Export"),
            prop("Overwrite", True),
        ))
    finally:
        try:
            if document is not None:
                document.dispose()
        finally:
            process.terminate()
            process.wait(timeout=5)


if __name__ == "__main__":
    export(sys.argv[1], sys.argv[2], sys.argv[3], json.loads(sys.argv[4]))
