"""
File contenente configurazioni, costanti comune e l'enumerativo relativo allo stato dell'ordine.

Viene importato nei moduli che lo utilizzano.
"""
from pathlib import Path
from enum import Enum

# Configurazioni database
LOCAL_ENDPOINT = "http://localhost:8000"
REGION = "eu-north-1"
TABLE_NAME = "Orders"
CUSTOMER_INDEX = "OrdersByCustomer"
STATUS_INDEX = "OrdersByStatus"

# Sort Key della tabella: valore fisso, c'è un solo item per ordine (PK = ORDER#<order_id>)
ORDER_SK = "METADATA"

# Formato dell'ID cliente: lettera C, due zeri e un numero che non inizia con zero
CUSTOMER_ID_PATTERN = r"C00[1-9]\d*"
CUSTOMER_ID_RULE = "lettera C seguita da due zeri e da un numero che non inizia con zero (es. C001, C00123)"

# Path
BASE_DIR = Path(__file__).resolve().parent
MOCK_ORDERS_JSON = BASE_DIR / "files" / "mock_orders.json"

# Enumerativi
class StatoOrdine(Enum):
    """
    Stato dell'ordine 
    """
    IN_ATTESA_SPEDIZIONE = "In attesa spedizione"
    IN_SPEDIZIONE = "In spedizione"
    EVASO = "Evaso"
    ANNULLATO = "Annullato"