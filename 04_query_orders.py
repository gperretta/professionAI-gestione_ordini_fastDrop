"""
04 - QUERY

PRE-REQUISITI

- Avere docker avviato con il container 'dynamodb-local' (vedi istruzioni in '01_create_table.py')
- Avere installato BotoCore e Boto3 con 'pip install boto3 botocore'
- Avere lanciato lo script '01_create_table.py'
- Avere lanciato lo script '02_insert_mock_orders.py' (altrimenti le ricerche non trovano ordini)

ISTRUZIONI

Per avviare lo script lanciare nel terminale il comando
'python 04_query_orders.py'

Lo script avvia un menu da terminale: l'utente sceglie la ricerca da eseguire e inserisce i relativi parametri.
"""
from datetime import datetime
from boto3.dynamodb.conditions import Key, Attr
from botocore.exceptions import BotoCoreError, ClientError
from connection import get_orders_table, describe_error, check_table_available
from config import StatoOrdine, ORDER_SK, CUSTOMER_INDEX, STATUS_INDEX, CUSTOMER_ID_PATTERN, CUSTOMER_ID_RULE
import re

# Connessione a dynamodb e recupero della tabella principale
table = get_orders_table()

def print_result(result):
    """Stampa una stringa formattata per ogni ordine trovato dalla query"""
    if not result["Items"]:
        print("Nessun ordine trovato!")
    else:
        for item in result["Items"]:
            print(f"{item['order_id']} | Stato: {StatoOrdine[item['status']].value} | Creato: {item['created_at']}")

def query_by_customer(customer_code : str):
    """Ricerca per id cliente"""
    all_items = []
    last_evaluated_key = None
    # Uso una query paginata
    while True:
        # Dinamicizzo i parametri per aggiungere eventualmente 'ExclusiveStartKey':
        # 1. Condizione su GSI1PK = CUSTOMER#<customer_id>
        query_params = {
            "IndexName": CUSTOMER_INDEX,
            "KeyConditionExpression": Key("GSI1PK").eq("CUSTOMER#" + customer_code)
        }
        if last_evaluated_key:
            # 2. Condizione per indicare il punto di partenza per la pagina successiva
            query_params['ExclusiveStartKey'] = last_evaluated_key

        query_result = table.query(**query_params)
        all_items.extend(query_result.get("Items", []))

        # Ultimo record della pagina
        last_evaluated_key = query_result.get("LastEvaluatedKey")
        if not last_evaluated_key:
            break # esce dal loop perché non ci sono altri dati da recuperare
    print_result({"Items" : all_items})

def query_by_customer_and_status(customer_code: str, status: StatoOrdine):
    """Ricerca per id cliente (indice OrdersByCustomer) e stato dell'ordine (filtro)"""
    all_items = []
    last_evaluated_key = None
    # Uso una query paginata
    while True:
        # Dinamicizzo i parametri per aggiungere eventualmente 'ExclusiveStartKey':
        # 1. Condizione su GSI1PK = CUSTOMER#<customer_id>
        # 2. Filtrato su attributo <status> (filtro applicato dopo la lettura degli ordini del cliente)
        query_params = {
            "IndexName": CUSTOMER_INDEX,
            "KeyConditionExpression": Key("GSI1PK").eq("CUSTOMER#" + customer_code),
            "FilterExpression" : Attr("status").eq(status.name)
        }
        if last_evaluated_key:
            # 3. Condizione per indicare il punto di partenza per la pagina successiva
            query_params['ExclusiveStartKey'] = last_evaluated_key

        query_result = table.query(**query_params)
        all_items.extend(query_result.get("Items", []))

        # Ultimo record della pagina
        last_evaluated_key = query_result.get("LastEvaluatedKey")
        if not last_evaluated_key:
            break # esce dal loop perché non ci sono altri dati da recuperare
    print_result({"Items" : all_items})

def query_by_customer_and_date_range(customer_code: str, start_date: str, end_date: str):
    """Ricerca per id cliente (indice OrdersByCustomer) e intervallo di date (chiave di ordinamento dell'indice)"""
    all_items = []
    last_evaluated_key = None
    # Uso una query paginata
    while True:
        # Dinamicizzo i parametri per aggiungere eventualmente 'ExclusiveStartKey':
        # 1. Condizione su GSI1PK = CUSTOMER#<customer_id>
        # 2. Condizione su GSI1SK compresa tra due date (formato YYYY-MM-DD); aggiungo ~ per includere tutti gli ordini dell’ultimo giorno (limite finale)
        query_params = {
            "IndexName": CUSTOMER_INDEX,
            "KeyConditionExpression": Key("GSI1PK").eq("CUSTOMER#" + customer_code) & Key("GSI1SK").between(start_date, end_date + "~")
        }
        if last_evaluated_key:
            # 3. Condizione per indicare il punto di partenza per la pagina successiva
            query_params['ExclusiveStartKey'] = last_evaluated_key

        query_result = table.query(**query_params)
        all_items.extend(query_result.get("Items", []))

        # Ultimo record della pagina
        last_evaluated_key = query_result.get("LastEvaluatedKey")
        if not last_evaluated_key:
            break # esce dal loop perché non ci sono altri dati da recuperare
    print_result({"Items" : all_items})

def query_order_status(order_id: str):
    """Ricerca di un singolo ordine tramite il suo id, per conoscere il suo stato di avanzamento"""
    # Lettura diretta per chiave primaria: PK = ORDER#<order_id> + SK fissa
    query_result = table.get_item(Key={"PK": "ORDER#" + order_id, "SK": ORDER_SK})
    order = query_result.get("Item")
    if order is None:
        print("Ordine non trovato!")
    else:
        print(f"Ordine {order['order_id']}: {StatoOrdine[order['status']].value} (creato il {order['created_at']})")
        # Le date di spedizione e annullamento sono presenti solo se l'ordine ha raggiunto quello stato
        if "shipped_at" in order:
            print(f"\tSpedito il: {order['shipped_at']}")
        if "canceled_at" in order:
            print(f"\tAnnullato il: {order['canceled_at']}")

def query_by_status(order_status: StatoOrdine):
    """Ricerca tutti gli ordini per un determinato stato"""
    all_items = []
    last_evaluated_key = None
    print(f"Ricerca ordini per stato: {order_status.value}...")
    # Uso una query paginata
    while True:
        # Dinamicizzo i parametri per aggiungere eventualmente 'ExclusiveStartKey':
        # 1. Condizione su GSI2PK = <status>
        query_params = {
            "IndexName": STATUS_INDEX,
            "KeyConditionExpression": Key("GSI2PK").eq(order_status.name),
        }
        if last_evaluated_key:
            # 2. Condizione per indicare il punto di partenza per la pagina successiva
            query_params['ExclusiveStartKey'] = last_evaluated_key

        query_result = table.query(**query_params)
        all_items.extend(query_result.get("Items", []))

        # Ultimo record della pagina
        last_evaluated_key = query_result.get("LastEvaluatedKey")
        if not last_evaluated_key:
            break # esce dal loop perché non ci sono altri dati da recuperare
    print_result({"Items" : all_items})

def query_by_status_and_date_range(order_status: StatoOrdine, start_date: str, end_date: str):
    """Ricerca per stato dell'ordine (indice OrdersByStatus) e intervallo di date di creazione (chiave di ordinamento dell'indice)"""
    all_items = []
    last_evaluated_key = None
    # Uso una query paginata
    while True:
        # Dinamicizzo i parametri per aggiungere eventualmente 'ExclusiveStartKey':
        # 1. Condizione su GSI2PK = <status>
        # 2. Condizione su GSI2SK compresa tra due date (formato YYYY-MM-DD); aggiungo ~ per includere tutti gli ordini dell'ultimo giorno (limite finale)
        query_params = {
            "IndexName": STATUS_INDEX,
            "KeyConditionExpression": Key("GSI2PK").eq(order_status.name) & Key("GSI2SK").between(start_date, end_date + "~")
        }
        if last_evaluated_key:
            # 3. Condizione per indicare il punto di partenza per la pagina successiva
            query_params['ExclusiveStartKey'] = last_evaluated_key

        query_result = table.query(**query_params)
        all_items.extend(query_result.get("Items", []))

        # Ultimo record della pagina
        last_evaluated_key = query_result.get("LastEvaluatedKey")
        if not last_evaluated_key:
            break # esce dal loop perché non ci sono altri dati da recuperare
    print_result({"Items" : all_items})

## INTERFACCIA
def ask_customer_code():
    """Chiede l'ID del cliente, ripetendo la domanda finché il formato non è valido"""
    while True:
        user_input = input("\nInserire l'ID del cliente (es. C001): ").strip()
        # Validazione formato dell'ID cliente (regex definita in config.py)
        if re.fullmatch(CUSTOMER_ID_PATTERN, user_input.upper()):
            return user_input.upper()
        print(f"{user_input} non è un ID cliente valido. L'ID è così composto: {CUSTOMER_ID_RULE}.")

def ask_order_id():
    """Chiede l'ID dell'ordine, ripetendo la domanda finché non è popolato"""
    while True:
        user_input = input("\nInserire l'ID dell'ordine: ").strip().lower()
        if len(user_input) == 0:
            print(f"L'ID dell'ordine è un campo obbligatorio")
            continue
        else:
            return user_input

def ask_date(message: str):
    """Chiede una data in formato YYYY-MM-DD, ripetendo la domanda finché non è valida"""
    while True:
        user_input = input(f"\n{message} (YYYY-MM-DD): ").strip()
        try:
            # strptime verifica anche che la data esista 
            dt_parsed = datetime.strptime(user_input, "%Y-%m-%d")
            return dt_parsed.strftime("%Y-%m-%d") # Data normalizzata
        except ValueError:
            print(f"{user_input} non è una data valida. Usare il formato YYYY-MM-DD (es. 2026-10-23).")

def ask_date_range():
    """Chiede data di inizio e di fine, ripetendo le domande finché l'intervallo non è valido"""
    while True:
        start_date = ask_date("Inserire la data di inizio")
        end_date = ask_date("Inserire la data di fine")
        # Le date sono in formato ISO, quindi si confrontano correttamente come testo
        if start_date <= end_date:
            return start_date, end_date
        print("La data di inizio non può essere successiva alla data di fine.")

def ui_customer_orders():
    customer_code = ask_customer_code()
    print(f"\n- Ordini del cliente {customer_code}")
    query_by_customer(customer_code)

def ui_customer_orders_to_ship():
    customer_code = ask_customer_code()
    print(f"\n- Ordini da spedire per il cliente {customer_code}")
    query_by_customer_and_status(customer_code, StatoOrdine.IN_ATTESA_SPEDIZIONE)

def ui_customer_orders_in_date_range():
    customer_code = ask_customer_code()
    start_date, end_date = ask_date_range()
    print(f"\n- Ordini del cliente {customer_code} dal {start_date} al {end_date}")
    query_by_customer_and_date_range(customer_code, start_date, end_date)

def ui_order_status():
    order_id = ask_order_id()
    print("\n- Stato di avanzamento dell'ordine")
    query_order_status(order_id)

def ui_orders_to_ship():
    print("\n- Ordini in attesa di spedizione (tutti i clienti)\n")
    query_by_status(StatoOrdine.IN_ATTESA_SPEDIZIONE)

def ui_orders_to_ship_in_date_range():
    start_date, end_date = ask_date_range()
    print(f"\n- Ordini in attesa di spedizione (tutti i clienti) creati dal {start_date} al {end_date}\n")
    query_by_status_and_date_range(StatoOrdine.IN_ATTESA_SPEDIZIONE, start_date, end_date)

# Voci del menu: è un dictionary con 
# chiave -> numero opzione (usato per la selezione via interfaccia utente)
# valore -> una tupla composta da 2 elementi, la descrizione da mostrare e la funzione da invocare
MENU = {
    "1": ("Ordini di un cliente", ui_customer_orders),
    "2": ("Ordini da spedire di un cliente", ui_customer_orders_to_ship),
    "3": ("Ordini di un cliente in un intervallo di date", ui_customer_orders_in_date_range),
    "4": ("Stato di avanzamento di un ordine", ui_order_status),
    "5": ("Tutti gli ordini in attesa di spedizione", ui_orders_to_ship),
    "6": ("Ordini in attesa di spedizione in un intervallo di date", ui_orders_to_ship_in_date_range),
}

def user_interface():
    """Menu da terminale per le ricerche: l'utente sceglie quale ricerca eseguire"""
    print("\n\n---- VISUALIZZAZIONE ORDINI ----")
    while True:
        print("\nScegli la ricerca da eseguire:")
        # Stampa le opzioni del menu
        for choice, (description, _) in MENU.items():
            print(f"  {choice}) {description}")
        print("  0) Esci") # Opzione statica -> uscita

        choice = input("\nScelta: ").strip()
        if choice == "0": # Uscita
            print("Arrivederci!")
            return
        if choice not in MENU: 
            print(f"'{choice}' non è una scelta valida.")
            continue

        try:
            # Invoca la funzione per avviare la funzionalità selezionata:
            # secondo elemento della tupla corrispondente alla chiave (choice) selezionata
            MENU[choice][1]()
        except (ClientError, BotoCoreError) as error:
            # Un errore del db (o di connessione) interrompe solo la ricerca in corso, non il menu
            print(f"\nImpossibile eseguire l'operazione: {describe_error(error)}")

if __name__ == "__main__":
    if check_table_available():
        try:
            user_interface()
        except (KeyboardInterrupt, EOFError):
            print("\nProgramma interrotto. Arrivederci!")
