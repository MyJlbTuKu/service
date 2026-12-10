from pathlib import Path

import qrcode

from app import FEEDBACK_URL

if __name__ == "__main__":
    file = Path(__file__).parent / "frontend/static/feedback_qr.png"
    qrcode.make(FEEDBACK_URL).save(file)
    print(file.name)

