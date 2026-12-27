"""Keep the requested language priority across OCRmyPDF's unordered language set."""
import os
from pathlib import Path
import shutil
import subprocess


def run_command(*arguments):
    environment = None
    if arguments and arguments[0] == 'ocrmypdf':
        # OCRmyPDF converts -l to a set in some supported releases. Enforce the
        # user's order at the actual Tesseract boundary, without touching text.
        position = arguments.index('-l') if '-l' in arguments else -1
        language = arguments[position+1] if position >= 0 and position+1 < len(arguments) else None
        if language not in ('vie', 'vie+eng'):
            raise ValueError('Ngôn ngữ OCR không hợp lệ.')
        executable = shutil.which('tesseract')
        wrapper = Path(__file__).resolve().parent/'bin/tesseract'
        if not executable or Path(executable).resolve() == wrapper:
            raise OSError('Tesseract executable is unavailable')
        environment = {**os.environ, 'PATH': str(wrapper.parent)+os.pathsep+os.environ.get('PATH', ''),
                       'MEDIAKIT_TESSERACT_EXECUTABLE': str(Path(executable).resolve()),
                       'MEDIAKIT_OCR_LANGUAGE': language}
    # Keep children in the worker's process group and retain its deadline/TTL.
    return subprocess.run(arguments, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=environment).stdout
