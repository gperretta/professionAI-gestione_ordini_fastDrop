"""
03 - OPERAZIONI CRUD SUGLI ORDINI

PRE-REQUISITI

- Avere docker avviato con il container 'dynamodb-local' (vedi istruzioni in '01_create_table.py')
- Avere lanciato lo script '01_create_table.py'
- Avere lanciato lo script '02_insert_mock_orders.py' (altrimenti le ricerche non trovano ordini)
- Avere installato BotoCore e Boto3 con 'pip install boto3 botocore'

ISTRUZIONI

Per avviare lo script lanciare nel terminale il comando
'python 03_crud_orders.py'

OPERAZIONI

- Create: inserisce un nuovo ordine (put_item); l'ID dell'ordine è un UUID generato automaticamente
- Read: legge un ordine tramite il suo ID (get_item), oppure tutti gli ordini presenti (scan)
- Update: cambia lo stato di un ordine (update_item): spedizione ed evasione. Ogni passaggio è ammesso solo dallo stato precedente.
          L'evasione è solo dimostrativa: in produzione la consegna sarebbe comunicata dal corriere o da un altro sistema
- Delete: elimina un ordine (delete_item - solo per scopi dimostrativi), oppure lo annulla senza cancellarlo fisicamente

Lo script avvia un menu da terminale e l'utente sceglie l'operazione da simulare-
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from botocore.exceptions import BotoCoreError, ClientError
from config import StatoOrdine, ORDER_SK, CUSTOMER_ID_PATTERN, CUSTOMER_ID_RULE
from connection import get_orders_table, describe_error, check_table_available
import re

# Connessione a dynamodb e recupero della tabella principale
table = get_orders_table()

def order_key(order_id: str):
    """Chiave primaria dell'ordine: PK = ORDER#<order_id>, SK fissa"""
    return {"PK": f"ORDER#{order_id}", "SK": ORDER_SK}

def current_timestamp():
    """Data e ora attuali in formato ISO 8601 UTC (ordinabile come testo)"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def print_formatted_order(order):
    """Stampa un ordine con una stringa formattata (dati principali, date di spedizione/annullamento e prodotti)"""
    if order is None:
        # L'ordine non esiste: il messaggio è già stato mostrato da get_order
        return

    print(f"{order['order_id']} | Cliente: {order['customer_id']} | "
          f"Stato: {StatoOrdine[order['status']].value} | Creato: {order['created_at']}")
    # Le date di spedizione e annullamento sono presenti solo se l'ordine ha raggiunto quello stato
    if "shipped_at" in order:
        print(f"\tSpedito il: {order['shipped_at']}")
    if "canceled_at" in order:
        print(f"\tAnnullato il: {order['canceled_at']}")
    for product in order["products"]:
        print(f"\t{product['quantity']} x {product['name']} ({product['unit_price']} euro)")


## CREATE
def create_order(customer_code: str, products: list):
    """Crea un nuovo ordine con un ID univoco (UUID). L'ordine sarà creato in stato IN_ATTESA_SPEDIZIONE"""
    # L'ID è un UUID generato qui (univoco)
    order_id = str(uuid4())
    # Uso date in formato ISO 8601 UTC affinché siano ordinabili come testo
    created_at = current_timestamp()
    status = StatoOrdine.IN_ATTESA_SPEDIZIONE

    # Boto3 non accetta i float, quindi converto i prezzi in Decimal
    for product in products:
        product["unit_price"] = Decimal(str(product["unit_price"]))

    # Creo l'oggetto da salvare
    order = {
        **order_key(order_id),
        "GSI1PK": f"CUSTOMER#{customer_code}",
        "GSI1SK": f"{created_at}#{order_id}",
        "GSI2PK": status.name,
        "GSI2SK": f"{created_at}#{order_id}",
        "customer_id": customer_code,
        "order_id": order_id,
        "created_at": created_at,
        "status": status.name,
        "products": products,
    }

    try:
        # uuid4() genera un identificativo con bassa probabilità di collisione;
        # in aggiunta la condizione consente l'inserimento solo se la coppia PK/SK non esiste già,
        # evitando di sovrascrivere gli ordini presenti
        table.put_item(
            Item=order,
            ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)"
        )
        print(f"\nOrdine {order_id} creato!")
        return order
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            print(f"L'ordine {order_id} esiste già!")
            return None
        raise


## READ
def get_order(order_id: str):
    """Recupera un ordine tramite il suo ID"""
    # get_item richiede la chiave primaria completa (PK + SK perché è una chiave composta)
    result = table.get_item(Key=order_key(order_id))
    order = result.get("Item")
    if order is None:
        print("Ordine non trovato!")
    return order

def get_all_orders():
    """Recupera tutti gli ordini presenti nella tabella, dal più vecchio al più recente"""
    # La tabella contiene solo ordini, quindi uno scan senza filtri li legge tutti.
    # Lo scan legge l'intera tabella: va bene per una demo, ma è costoso su tabelle grandi.
    items = []
    kwargs = {}
    while True:
        result = table.scan(**kwargs)
        items.extend(result["Items"])
        # DynamoDB restituisce max. 1 MB di dati per chiamata: se ce ne sono altri, riparto dall'ultimo letto
        if "LastEvaluatedKey" not in result:
            break
        kwargs["ExclusiveStartKey"] = result["LastEvaluatedKey"]
    # created_at è in formato ISO 8601, quindi si ordina correttamente come testo
    return sorted(items, key=lambda order: order["created_at"])


## UPDATE
def update_order_status(order_id: str, new_status: StatoOrdine):
    """Aggiorna lo stato dell'ordine"""
    # Lo stato è salvato anche in GSI2PK (chiave dell'indice per stato): vanno aggiornati insieme,
    # altrimenti l'ordine resterebbe nell'indice sotto il vecchio stato.
    update_expression = "SET #st = :status, GSI2PK = :status"
    values = {":status": new_status.name}

    # Se l'ordine viene spedito o annullato, salvo anche la data in cui è avvenuto
    condition = "attribute_exists(PK)"
    if new_status == StatoOrdine.IN_SPEDIZIONE:
        update_expression += ", shipped_at = :changed_at"
        values[":changed_at"] = current_timestamp()
        # Posso spedire solo un ordine in attesa di spedizione
        condition += " AND #st = :st_ok_to_ship"
        values[":st_ok_to_ship"] = StatoOrdine.IN_ATTESA_SPEDIZIONE.name
    elif new_status == StatoOrdine.ANNULLATO:
        update_expression += ", canceled_at = :changed_at"
        values[":changed_at"] = current_timestamp()
        # Posso annullare solo un ordine non ancora spedito
        condition += " AND #st = :st_ok_to_cancel"
        values[":st_ok_to_cancel"] = StatoOrdine.IN_ATTESA_SPEDIZIONE.name
    elif new_status == StatoOrdine.EVASO:
        # Posso evadere solo un ordine già in spedizione (nessuna data da salvare)
        condition += " AND #st = :st_ok_to_deliver"
        values[":st_ok_to_deliver"] = StatoOrdine.IN_SPEDIZIONE.name

    try:
        table.update_item(
            Key=order_key(order_id),
            UpdateExpression=update_expression,
            ConditionExpression=condition,
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues=values,
        )
        print(f"Stato aggiornato a: {new_status.value}")
        return True
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            order = table.get_item(Key=order_key(order_id)).get("Item")
            if order is None:
                print("Ordine non trovato, impossibile aggiornarne lo stato!")
            else:
                print(f"Impossibile passare a '{new_status.value}': l'ordine è in stato '{StatoOrdine[order['status']].value}'")
            return False
        raise

def ship_order(order_id: str):
    """Porta l'ordine in spedizione. Ammesso solo se l'ordine è in attesa di spedizione."""
    return update_order_status(order_id, StatoOrdine.IN_SPEDIZIONE)

def deliver_order(order_id: str):
    """
    Segna l'ordine come evaso (consegnato al cliente). Ammesso solo se l'ordine è in spedizione.
    Sviluppato solo per scopi dimostrativi: in produzione la consegna sarebbe comunicata dal corriere o da un altro sistema.
    """
    return update_order_status(order_id, StatoOrdine.EVASO)

## DELETE
def cancel_order(order_id: str):
    """Annulla l'ordine. Non è una cancellazione fisica."""
    return update_order_status(order_id, StatoOrdine.ANNULLATO)

def delete_order(order_id: str):
    """Cancellazione fisica dell'ordine dal db. Sviluppato solo per scopi dimostrativi, non è una best practice."""
    try:
        table.delete_item(
            Key=order_key(order_id),
            ConditionExpression="attribute_exists(PK)"
        )
        print("Ordine eliminato!")
        return True
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            print("Ordine non trovato, impossibile eliminarlo!")
            return False
        raise


## INTERFACCIA
def ask_order_id(message: str):
    """Chiede l'ID dell'ordine, ripetendo la domanda finché non viene inserito un valore"""
    while True:
        # strip e lower: tolgo gli spazi e uso le minuscole, come negli UUID salvati
        order_id = input(f"\n{message}: ").strip().lower()
        if len(order_id) == 0:
            print("L'ID dell'ordine è un campo obbligatorio")
            continue
        return order_id

def ui_create():
    print("\n-- CREATE: nuovo ordine --")
    while True:
        customer_code_input = input("\nInserire un ID del cliente (es. C001): ").strip()
        # Validazione formato dell'ID cliente (regex definita in config.py)
        if re.fullmatch(CUSTOMER_ID_PATTERN, customer_code_input.upper()):
            customer_code = customer_code_input.upper()
            break
        else:
            print(f"{customer_code_input} non è un ID cliente valido. L'ID è così composto: {CUSTOMER_ID_RULE}.")
            continue

    while True:
        product_code = input("\nInserire il codice prodotto da ordinare: ").strip()
        if len(product_code) == 0:
            print("Il codice prodotto è un campo obbligatorio")
            continue
        else:
            break

    while True:
        product_name = input("\nInserire il nome del prodotto da ordinare: ").strip()
        if len(product_name) == 0:
            print("Il nome del prodotto è un campo obbligatorio")
            continue
        else:
            break
    
    while True:
        quantity_input = input("\nInserire la quantità da ordinare: ").strip()
        try:
            quantity = int(quantity_input)
            if quantity <= 0:
                print(f"La quantità {quantity} non è valida. Deve essere un numero positivo.")
                continue
            else:
                break
        except ValueError:
            print(f"La quantità {quantity_input} non è un numero valido.")
            continue

    while True:
        # Leggo il prezzo direttamente come Decimal (accetto anche la virgola come separatore)
        unit_price_input = input("\nInserire il prezzo unitario del prodotto (es. 1.20): ").strip().replace(",", ".")
        try:
            unit_price = Decimal(unit_price_input)
        except InvalidOperation:
            print(f"Il prezzo unitario {unit_price_input} non è un numero valido.")
            continue
        # is_finite() esclude valori come 'nan' e 'inf', che DynamoDB non accetta
        if not unit_price.is_finite() or unit_price <= 0:
            print(f"Il prezzo unitario {unit_price_input} non è valido. Deve essere un numero positivo.")
            continue
        else:
            break

    order = create_order(customer_code, [
        {"product_code": product_code, "name": product_name, "quantity": quantity, "unit_price": unit_price},
    ])
    print_formatted_order(order)

def ui_read_one():
    print("\n-- READ: singolo ordine --")
    order_id = ask_order_id("Inserisci l'ID dell'ordine da visualizzare")
    print_formatted_order(get_order(order_id))

def ui_read_all():
    print("\n-- READ: tutti gli ordini --")
    orders = get_all_orders()
    if len(orders) == 0:
        print("Nessun ordine presente!")
        return
    print(f"Ordini trovati: {len(orders)}\n")
    for order in orders:
        print_formatted_order(order)

def ui_ship():
    print("\n-- UPDATE: porta un ordine in spedizione --")
    order_id = ask_order_id("Inserisci l'ID dell'ordine da portare in spedizione")
    ship_order(order_id)
    # Mostro l'ordine a prescindere dall'esito della modifica:
    # ESITO OK -> mostra all'utente l'ordine aggiornato
    # ESITO KO -> mostra all'utente l'ordine iniziale/corrente
    print_formatted_order(get_order(order_id))

def ui_deliver():
    print("\n-- UPDATE: segna un ordine come evaso (solo dimostrativo) --")
    order_id = ask_order_id("Inserisci l'ID di un ordine in spedizione da segnare come evaso")
    deliver_order(order_id)
    # Mostro l'ordine a prescindere dall'esito della modifica (vedi ui_ship)
    print_formatted_order(get_order(order_id))

def ui_cancel():
    print("\n-- DELETE (cancellazione logica -> ANNULLAMENTO) --")
    order_id = ask_order_id("Inserisci l'ID di un ordine ancora in attesa di spedizione da annullare")
    cancel_order(order_id)
    # Mostro l'ordine a prescindere dall'esito della modifica:
    # ESITO OK -> mostra all'utente l'ordine aggiornato
    # ESITO KO -> mostra all'utente l'ordine iniziale/corrente
    print_formatted_order(get_order(order_id))

def ui_delete():
    print("\n-- DELETE (cancellazione fisica) --")
    order_id = ask_order_id("Inserisci l'ID dell'ordine da cancellare fisicamente dal db")
    delete_order(order_id)

# Voci del menu: è un dictionary con 
# chiave -> numero opzione (usato per la selezione via interfaccia utente)
# valore -> una tupla composta da 2 elementi, la descrizione da mostrare e la funzione da invocare
MENU = {
    "1": ("CREATE - Crea un nuovo ordine", ui_create),
    "2": ("READ - Leggi un ordine tramite ID", ui_read_one),
    "3": ("READ - Leggi tutti gli ordini", ui_read_all),
    "4": ("UPDATE - Porta un ordine in spedizione", ui_ship),
    "5": ("UPDATE - Segna un ordine come evaso (solo dimostrativo)", ui_deliver),
    "6": ("DELETE - Annulla un ordine (cancellazione logica)", ui_cancel),
    "7": ("DELETE - Elimina un ordine dal db (cancellazione fisica)", ui_delete),
}

def user_interface():
    """Menu da terminale per le operazioni CRUD: l'utente sceglie quale operazione simulare"""
    print("\n\n---- INTERFACCIA CRUD ----")
    while True:
        print("\nScegli l'operazione da simulare:")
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
            # Un errore del db (o di connessione) interrompe l'operazione in corso, non il menu
            print(f"\nImpossibile eseguire l'operazione: {describe_error(error)}")


if __name__ == "__main__":
    if check_table_available():
        try:
            user_interface()
        except (KeyboardInterrupt, EOFError):
            print("\nProgramma interrotto. Arrivederci!")
