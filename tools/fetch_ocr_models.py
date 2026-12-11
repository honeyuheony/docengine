"""`docengine fetch-ocr-models <폴더>`와 같다. 받기 코드는 docengine.engines.image.fetch_models에 있다."""

import sys

from docengine.cli import main

if __name__ == "__main__":
    sys.exit(main(["fetch-ocr-models", *sys.argv[1:]]))
