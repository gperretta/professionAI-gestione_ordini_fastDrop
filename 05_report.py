"""
05 - REPORT

PRE-REQUISITI

- Avere docker avviato con il container 'dynamodb-local' (vedi istruzioni in '01_create_table.py')
- Avere lanciato lo script '01_create_table.py'
- Avere lanciato lo script '02_insert_mock_orders.py' (altrimenti le ricerche non trovano ordini)
- Avere installato BotoCore e Boto3 con 'pip install boto3 botocore'

ISTRUZIONI

Per avviare lo script lanciare nel terminale il comando
'python 05_report.py'

REPORT

Conta gli ordini creati in un periodo e somma il loro totale in euro, raggruppando per stato attuale.
Il periodo può essere: oggi (report giornaliero) oppure un intervallo scelto dall'utente.
Le date sono in formato "YYYY-MM-DD" e in UTC, come le date di creazione degli ordini.
"""
from boto3.dynamodb.conditions import Key
from datetime import datetime, timezone
from decimal import Decimal
from config import StatoOrdine, STATUS_INDEX
from connection import get_orders_table, describe_error, check_table_available
from botocore.exceptions import BotoCoreError, ClientError

# Connessione a dynamodb e recupero della tabella principale
table = get_orders_table()

def get_orders_by_status_and_period(order_status: StatoOrdine, start_date: str, end_date: str):
    """Restituisce gli ordini con un determinato stato creati nel periodo (primo e ultimo giorno inclusi)"""
    all_items = []
    last_evaluated_key = None
    # Uso una query paginata
    while True:
        # Dinamicizzo i parametri per aggiungere eventualmente 'ExclusiveStartKey':
        # 1. Condizione su GSI2PK = <status>
        # 2. Condizione su GSI2SK compresa tra due date (formato YYYY-MM-DD); aggiungo ~ per includere tutti gli ordini dell'ultimo giorno
        query_params = {
            "IndexName": STATUS_INDEX,
            "KeyConditionExpression": Key("GSI2PK").eq(order_status.name) & Key("GSI2SK").between(start_date, end_date + "~"),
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
    return all_items

def calc_order_amount(order):
    """Calcola l'importo totale dell'ordine sommando gli importi pagati per ogni prodotto"""
    return sum(Decimal(product["quantity"]) * product["unit_price"] for product in order.get("products", []))

def orders_report(start_date: str, end_date: str):
    """
    Genera il report degli ordini creati in un periodo, raggruppati per stato attuale.

    start_date (str) : primo giorno del periodo, formato "YYYY-MM-DD"
    end_date (str) : ultimo giorno del periodo (incluso), formato "YYYY-MM-DD"
    Per il report di un solo giorno le due date coincidono.
    """
    print(f"\n-- REPORT ORDINI CREATI dal {start_date} al {end_date} --\n")
    tot_orders_count = 0
    tot_orders_sum = Decimal("0")

    # Una query per ogni stato
    for status in StatoOrdine:
        # Ricerca elementi
        items_list = get_orders_by_status_and_period(status, start_date, end_date)

        # Contatori per stato
        items_count = len(items_list)
        items_sum = sum(calc_order_amount(item) for item in items_list)

        # Contatori generali
        tot_orders_count += items_count
        tot_orders_sum += items_sum

        print(f"{status.value}: {items_count} ordini, totale {items_sum:.2f}")

    print(f"Totale: {tot_orders_count} ordini, totale {tot_orders_sum:.2f}")

def select_interval():
    """Chiede all'utente il periodo del report e restituisce (start_date, end_date) in formato YYYY-MM-DD"""
    # Data odierna in UTC (come le date degli ordini)
    today = datetime.now(timezone.utc)

    print("\n\nScegli l'intervallo di tempo per cui vuoi visualizzare il report")
    print("1. Oggi")
    print("2. Intervallo personalizzato")

    while True:
        choice = input("\nScelta (1 oppure 2): ").strip()
        if choice == "1":
            day = today.strftime("%Y-%m-%d")
            return day, day

        if choice == "2":
            while True:
                start_date = input("Data inizio (YYYY-MM-DD): ").strip()
                try:
                    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
                    start_date = start_dt.strftime("%Y-%m-%d") # Data normalizzata
                    break
                except ValueError:
                    print("Formato data non valido. Usa YYYY-MM-DD.")
                    continue

            while True:
                end_date = input("Data fine (YYYY-MM-DD): ").strip()
                try:
                    end_dt = datetime.strptime(end_date, "%Y-%m-%d")
                    end_date = end_dt.strftime("%Y-%m-%d") # Data normalizzata
                except ValueError:
                    print("Formato data non valido. Usa YYYY-MM-DD.")
                    continue

                if end_dt < start_dt:
                    print("Intervallo non valido: la data finale non può precedere la data iniziale.")
                    continue
                else:
                    break

            return start_date, end_date

        print("Scelta non valida. Inserire 1 oppure 2.")


def user_interface():
    start_date, end_date = select_interval()
    try:
        orders_report(start_date, end_date)
    except (ClientError, BotoCoreError) as error:
        # Un errore del db (o di connessione) interrompe solo la generazione del report
        print(f"Impossibile eseguire l'operazione: {describe_error(error)}")


if __name__ == "__main__":
    if check_table_available():
        try:
            user_interface()
        except (KeyboardInterrupt, EOFError):
            print("\nProgramma interrotto. Arrivederci!")
