"""
02 - CARICAMENTO ORDINI MOCK

PRE-REQUISITI

- Avere docker avviato con il container 'dynamodb-local' (vedi istruzioni in '01_create_table.py')
- Avere lanciato lo script '01_create_table.py'
- Avere installato BotoCore e Boto3 con 'pip install boto3 botocore'

ISTRUZIONI

Per avviare lo script lanciare nel terminale il comando
'python 02_insert_mock_orders.py'

Carica nella tabella DynamoDB gli ordini contenuti nel file indicato da MOCK_ORDERS_JSON (config.py).
I prezzi unitari vengono convertiti in Decimal. Gli ordini già presenti non vengono sovrascritti, 
così lo script può essere eseguito nuovamente.
"""
from config import MOCK_ORDERS_JSON
from connection import get_orders_table, describe_error
import json
from json import JSONDecodeError
from botocore.exceptions import BotoCoreError, ClientError
from decimal import Decimal


def main():
    # Connessione al db e recupero tabella
    table = get_orders_table()

    # Leggo il file JSON
    try:
        with open(MOCK_ORDERS_JSON, encoding="utf-8") as file:
            print(f"Leggendo da {MOCK_ORDERS_JSON}...")
            orders = json.load(file)

        # Inserisco gli ordini mock evitando duplicati (es. in caso di errata riesecuzione)
        count_inserted = 0
        count_existing = 0
        for order in orders:
            for product in order.get("products", []):
                product["unit_price"] = Decimal(product["unit_price"])

            try:
                # La condizione consente l'inserimento solo se la coppia PK/SK non esiste già,
                # evitando di sovrascrivere gli ordini presenti in caso di riesecuzione
                table.put_item(
                    Item=order,
                    ConditionExpression="attribute_not_exists(PK) AND attribute_not_exists(SK)"
                )
                count_inserted += 1
            except ClientError as cerror:
                cerr_code = cerror.response.get("Error", {}).get("Code")
                if cerr_code == "ConditionalCheckFailedException":
                    # Se la ConditionExpression non è soddisfatta, l'ordine esiste già
                    count_existing += 1
                else:
                    raise

        print(f"Inseriti: {count_inserted}\nNon inseriti perché già presenti: {count_existing}")
    # Errori relativi all'esistenza del file o al formato del file JSON
    except FileNotFoundError:
        print("File non esistente o path non valido. Impossibile caricare gli ordini.")
    except JSONDecodeError as cerror:
        print(f"JSON non valido alla riga {cerror.lineno} - colonna {cerror.colno}: {cerror.msg}. Impossibile caricare gli ordini.")

if __name__ == "__main__":
    # Non invoco check_table_available() di connection.py prima del main per evitare chiamate "inutili"
    # prima di verificare che il file MOCK_ORDERS_JSON esista e sia valido e si possa procedere con l'inserimento
    try:
        main()
    except (ClientError, BotoCoreError) as error:
        #  Un errore del db (o di connessione) interrompe l'operazione in corso
        print(f"Impossibile eseguire l'operazione su DynamoDB: {describe_error(error)}")


