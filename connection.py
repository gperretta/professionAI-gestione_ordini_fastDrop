"""
File contenente i metodi di creazione connessione, recupero della tabella principale e
relative verifiche e descrizione di eventuali errori che ne risultano.

Viene importato nei moduli che lo utilizzano.
"""
from config import LOCAL_ENDPOINT, REGION, TABLE_NAME
from botocore.exceptions import BotoCoreError, ClientError, ConnectTimeoutError, EndpointConnectionError
import boto3


def create_connection():
    # Le credenziali "local" sono fittizie e vanno bene solo per DynamoDB Local. Passare ad AWS richiede di cambiare endpoint_url e credenziali.
    return boto3.resource("dynamodb", endpoint_url=LOCAL_ENDPOINT,
        region_name=REGION, aws_access_key_id="local", aws_secret_access_key="local",
    )

def get_orders_table():
    dynamodb = create_connection()
    return dynamodb.Table(TABLE_NAME)

def describe_error(error: Exception):
    """
    Ritorna un messaggio leggibile sia in caso di BotoCoreError che di ClientError:

    - BotoCoreError -> container non avviato/non raggiungibile; es. EndpointConnectionError, ConnectTimeoutError
    - ClientError -> container raggiungibile, ma risponde con un errore; es. ResourceNotFoundException se tabella non trovata
    """
    # Se è un errore di connessione
    if isinstance(error, (EndpointConnectionError, ConnectTimeoutError)):
        return f"DynamoDB non raggiungibile su {LOCAL_ENDPOINT}: verificare che il container 'dynamodb-local' sia avviato."
    # Se è una risposta con errore
    if isinstance(error, ClientError):
        details = error.response.get("Error", {})
        code = details.get("Code", "errore sconosciuto")
        # La tabella che sto provando a interrogare non esiste
        if code == "ResourceNotFoundException":
            return f"tabella {TABLE_NAME} non trovata: eseguire prima '01_create_table.py'."

        # Errore generico altrimenti
        return f"{details.get('Message', 'errore generico')} ({code})"

    return str(error)

def check_table_available():
    """Verifica la raggiungibilità di DynamoDB e la presenza della tabella. Se raggiungibili ritorna True, altrimenti False"""
    try:
        table = get_orders_table()
        table.meta.client.describe_table(TableName=TABLE_NAME)

        # Se non ci sono eccezioni, la tabella è raggiungibile -> TRUE
        return True
    except (ClientError, BotoCoreError) as error:
        # In caso di qualsiasi tipo di eccezione -> FALSE + stampa un messaggio leggibile
        print(f"Impossibile usare la tabella {TABLE_NAME}: {describe_error(error)}")
        return False
