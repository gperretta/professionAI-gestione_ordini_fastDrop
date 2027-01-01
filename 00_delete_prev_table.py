"""
00 - CANCELLAZIONE TABELLA PRINCIPALE

PRE-REQUISITI

- Avere docker installato con l'immagine 'amazon/dynamodb-local' (pull da docker hub)

ISTRUZIONI

1. Avvia localmente docker
2. Lanciare nel terminale il comando
'docker run -d --name dynamodb-local -p 8000:8000 amazon/dynamodb-local:latest -jar DynamoDBLocal.jar -sharedDb'
3. Verificare sia stato avviato correttamente con il comando 'docker ps' oppure da docker desktop (es. log o containers)
    A questo punto, sarà possibile comunicare localmente con DynamoDB usando la porta 8000.
4. Per avviare lo script lanciare nel terminale il comando
'python 00_delete_prev_table.py'

Usare questo script per eliminare la tabella Orders (valore di TABLE_NAME in config.py) già esistente, lì dove necessario.
ATTENZIONE: Eliminare la tabella, elimina di conseguenza tutti gli elementi già presenti al suo interno.
"""
from config import TABLE_NAME
from connection import create_connection, describe_error
from botocore.exceptions import BotoCoreError, ClientError

try:
    print(f"\nConnessione...")
    # Connessione a dynamodb
    dynamodb = create_connection()
    table = dynamodb.Table(TABLE_NAME)
    
    print(f"Eliminazione tabella {TABLE_NAME}")
    table.delete()
    table.wait_until_not_exists()

    print(f"Tabella {TABLE_NAME} eliminata.")
except (ClientError, BotoCoreError) as error:
    # La tabella da eliminare non esiste
    if isinstance(error, ClientError) and error.response.get("Error", {}).get("Code") == "ResourceNotFoundException":
        print(f"Non è possibile eliminare la tabella {TABLE_NAME}: la tabella non esiste!")
    else:
        # Altro errore: di connessione (BotoCoreError) o risposta con errore di DynamoDB (ClientError)
        print(f"Impossibile eliminare la tabella {TABLE_NAME}: {describe_error(error)}")
