from datetime import datetime
from zoneinfo import ZoneInfo

ahora = datetime.now(ZoneInfo("America/Bogota"))
print("Hora actual:", ahora.strftime("%Y-%m-%d %H:%M:%S %Z"))
