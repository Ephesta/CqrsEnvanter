"""Uygulamayı başlatır.

    python run.py           -> http://localhost:5000
    python run.py --seed    -> örnek verilerle başlatır (olay deposu boşsa)
"""

import sys

from app import create_app
from app.seed import seed

app = create_app()

if __name__ == "__main__":
    if "--seed" in sys.argv:
        count = seed(app.extensions["container"].command_bus)
        print(f"Örnek veri: {count} ürün yüklendi" if count else "Olay deposu dolu, örnek veri atlandı")
    app.run(host="127.0.0.1", port=5000, debug=False)
